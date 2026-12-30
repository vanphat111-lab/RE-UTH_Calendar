import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

import httpx
from fastapi import FastAPI

from uth_core.api import health, protocol
from uth_core.api.v1 import (
    account,
    admin,
    deadlines,
    delivery,
    donations,
    notifications,
    retention,
    schedules,
    system,
)
from uth_core.api.v1 import calendar as calendar_api
from uth_core.application.accounts import Accounts
from uth_core.application.calendar import Calendar
from uth_core.application.deadlines import Deadlines
from uth_core.application.delivery import Deliveries
from uth_core.application.notifications import Reminders
from uth_core.application.payments import Payments
from uth_core.application.schedules import Schedules
from uth_core.application.status import Status
from uth_core.bootstrap.settings import Settings
from uth_core.infrastructure import database, logging
from uth_core.infrastructure.accounts import PostgresAccounts
from uth_core.infrastructure.admin import PostgresAdmin
from uth_core.infrastructure.calendar import PostgresCalendar
from uth_core.infrastructure.calendar_sync import Publisher
from uth_core.infrastructure.calendar_worker import Scanner
from uth_core.infrastructure.deadlines import PostgresCompletions
from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.infrastructure.jobs import PostgresJobs
from uth_core.infrastructure.notifications import PostgresNotifications
from uth_core.infrastructure.payments import PostgresPayments
from uth_core.infrastructure.retention import PostgresRetention
from uth_core.infrastructure.scheduler import Scheduler
from uth_core.infrastructure.sessions import Cipher, PostgresSessions
from uth_core.infrastructure.users import PostgresUsers
from uth_core.integrations.caldera import Caldera, CalendarError
from uth_core.integrations.payos import PayOSGateway
from uth_core.integrations.uth.calendar import UthCalendar
from uth_core.integrations.uth.moodle import ORIGINS
from uth_core.integrations.uth.moodle_transport import MoodleTransport
from uth_core.integrations.uth.portal import token_expiry
from uth_core.integrations.uth.status import reachable
from uth_core.integrations.uth.transport import UthLogin
from uth_core.integrations.weather import WeatherApi
from uth_core.modules.admin import OPERATIONS as ADMIN_OPERATIONS
from uth_core.modules.payments import CHECK
from uth_core.modules.sessions import Provider, Sessions


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()  # pyright: ignore[reportCallIssue] - reads DATABASE_URL from env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.configure(config.log_level)
        engine = database.create_database(config.database_url.get_secret_value())
        app.state.engine = engine
        app.state.users = PostgresUsers(engine)
        try:
            async with (
                httpx.AsyncClient(timeout=10, trust_env=False) as http,
                httpx.AsyncHTTPTransport(retries=0, trust_env=False) as pool,
                MoodleTransport(config.uth_concurrency) as course,
                MoodleTransport(config.uth_concurrency) as thnn,
            ):
                app.state.http = http
                app.state.sessions = None
                app.state.uth_calendar = None
                cipher = None
                transport = UthLogin(
                    pool,
                    config.uth_concurrency,
                    moodle_pools={Provider.COURSE: course, Provider.THNN: thnn},
                )
                sessions = None
                calendar = None
                if config.encryption_key:
                    cipher = Cipher(config.encryption_key.get_secret_value())
                    sessions = Sessions(
                        PostgresSessions(engine, cipher, token_expiry),
                        transport,
                        config.uth_cache_size,
                    )
                    app.state.sessions = sessions
                    calendar = UthCalendar(sessions, transport)
                    app.state.uth_calendar = calendar
                client = Caldera(
                    http,
                    config.caldera_api_url,
                    config.caldera_api_key.get_secret_value() if config.caldera_api_key else "",
                    config.caldera_redirect_uri,
                )
                service = Calendar(PostgresCalendar(engine), client)
                app.state.calendar = service
                if calendar and client.enabled:
                    calendar.observe = service.observe
                app.state.accounts = Accounts(
                    PostgresAccounts(engine, cipher, pause_calendar=client.enabled),
                    transport,
                    sessions,
                )
                app.state.deadlines = Deadlines(
                    app.state.accounts, app.state.uth_calendar, PostgresCompletions(engine), ORIGINS
                )
                weather = WeatherApi(
                    http,
                    config.weather_api_key.get_secret_value() if config.weather_api_key else None,
                )
                app.state.schedules = Schedules(app.state.accounts, app.state.uth_calendar, weather)
                app.state.status = Status(
                    portal=partial(reachable, pool, Provider.PORTAL),
                    course=partial(reachable, course, Provider.COURSE),
                    thnn=partial(reachable, thnn, Provider.THNN),
                    database=partial(database.ready, engine, config.ready_timeout),
                )

                async def evict(uid: int) -> None:
                    if calendar:
                        calendar.evict_user(uid)
                    if sessions:
                        await sessions.evict_user(uid)

                outbox = PostgresDeliveries(engine, evict)
                app.state.deliveries = Deliveries(outbox)
                app.state.preferences = PostgresNotifications(
                    engine, list(config.client_tokens), outbox
                )
                jobs = PostgresJobs(engine)
                app.state.retention = PostgresRetention(
                    engine, outbox, jobs, app.state.deliveries.notify, evict
                )
                scheduler = Scheduler(
                    jobs,
                    app.state.deadlines.cleanup,
                    weather,
                    reminders=Reminders(
                        app.state.preferences,
                        app.state.schedules,
                        app.state.deadlines,
                        app.state.deliveries.notify,
                    )
                    if calendar
                    else None,
                    expire_deliveries=outbox.expire,
                    retention=app.state.retention.run,
                    clients=tuple(config.client_tokens),
                )
                app.state.scheduler = scheduler
                app.state.jobs = scheduler.worker
                app.state.admin = PostgresAdmin(
                    engine,
                    jobs,
                    outbox,
                    app.state.preferences,
                    weather,
                    config.admin_ids,
                    app.state.deliveries.notify,
                )
                scheduler.worker.handlers.update(
                    dict.fromkeys(ADMIN_OPERATIONS, app.state.admin.run)
                )
                app.state.payments = None
                if config.payos_client_id and config.payos_api_key and config.payos_checksum_key:
                    payments = Payments(
                        PayOSGateway(
                            http,
                            config.payos_client_id.get_secret_value(),
                            config.payos_api_key.get_secret_value(),
                            config.payos_checksum_key.get_secret_value(),
                        ),
                        PostgresPayments(engine, jobs, outbox),
                        config.admin_ids,
                        scheduler.worker.wake.set,
                        app.state.deliveries.notify,
                    )
                    app.state.payments = payments
                    scheduler.worker.handlers[CHECK] = payments.check
                workers = []
                if config.jobs_enabled:
                    scheduler.start()
                    if client.enabled:
                        workers.append(asyncio.create_task(Publisher(engine, service).run()))
                        if calendar:
                            workers.append(asyncio.create_task(Scanner(engine, calendar).run()))
                try:
                    yield
                finally:
                    for task in workers:
                        task.cancel()
                    await asyncio.gather(*workers, return_exceptions=True)
                    if config.jobs_enabled:
                        await scheduler.close()
                    if calendar is not None:
                        await calendar.close()
                    if sessions is not None:
                        await sessions.close()
        finally:
            await engine.dispose()

    app = FastAPI(title="uthCalendar Core", version="1.0.0", lifespan=lifespan, redoc_url=None)
    app.state.settings = config
    protocol.install(app)
    app.add_exception_handler(CalendarError, calendar_api.error)
    app.include_router(calendar_api.router)
    app.include_router(health.router)
    app.include_router(account.router)
    app.include_router(admin.router)
    app.include_router(schedules.router)
    app.include_router(deadlines.router)
    app.include_router(system.router)
    app.include_router(delivery.router)
    app.include_router(notifications.router)
    app.include_router(retention.router)
    app.include_router(donations.router)
    return app
