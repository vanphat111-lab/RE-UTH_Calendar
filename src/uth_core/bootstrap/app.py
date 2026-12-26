from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from uth_core.api import health, protocol
from uth_core.api.v1 import account
from uth_core.application.accounts import Accounts
from uth_core.bootstrap.settings import Settings
from uth_core.infrastructure import database, logging
from uth_core.infrastructure.accounts import PostgresAccounts
from uth_core.infrastructure.sessions import Cipher, PostgresSessions
from uth_core.infrastructure.users import PostgresUsers
from uth_core.integrations.uth.calendar import UthCalendar
from uth_core.integrations.uth.portal import token_expiry
from uth_core.integrations.uth.transport import UthLogin
from uth_core.modules.sessions import Sessions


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
            ):
                app.state.http = http
                app.state.sessions = None
                app.state.uth_calendar = None
                cipher = None
                transport = UthLogin(pool, config.uth_concurrency)
                sessions = None
                if config.encryption_key:
                    cipher = Cipher(config.encryption_key.get_secret_value())
                    sessions = Sessions(
                        PostgresSessions(engine, cipher, token_expiry),
                        transport,
                        config.uth_cache_size,
                    )
                    app.state.sessions = sessions
                    app.state.uth_calendar = UthCalendar(sessions, transport)
                app.state.accounts = Accounts(PostgresAccounts(engine, cipher), transport, sessions)
                try:
                    yield
                finally:
                    if sessions is not None:
                        await sessions.close()
        finally:
            await engine.dispose()

    app = FastAPI(title="uthCalendar Core", version="1.0.0", lifespan=lifespan, redoc_url=None)
    app.state.settings = config
    protocol.install(app)
    app.include_router(health.router)
    app.include_router(account.router)
    return app
