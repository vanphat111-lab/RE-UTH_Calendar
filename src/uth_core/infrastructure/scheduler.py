from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from uth_core.application.jobs import Worker
from uth_core.application.notifications import Reminders
from uth_core.integrations.weather import COORDINATES, WeatherApi
from uth_core.modules.jobs import Claim, Handler, Job, JobStore, PermanentFailure
from uth_core.modules.notifications import REMINDER
from uth_core.modules.retention import CLEANUP as RETENTION_CLEANUP
from uth_core.modules.retention import MAINTENANCE, OPERATIONS

LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
CLEANUP = "deadlines.cleanup"
WEATHER = "weather.refresh"


def utc_now() -> datetime:
    return datetime.now(UTC)


class Scheduler:
    """Cron plans durable jobs. Only the worker runs their handlers."""

    def __init__(
        self,
        store: JobStore,
        cleanup: Callable[[datetime], Awaitable[int]],
        weather: WeatherApi,
        clock: Callable[[], datetime] = utc_now,
        *,
        reminders: Reminders | None = None,
        retention: Handler | None = None,
        clients: tuple[str, ...] = (),
        expire_deliveries: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.expire_deliveries = expire_deliveries
        self.clock = clock
        self.weather = weather
        self.cleanup = cleanup
        self.worker = Worker(store, {CLEANUP: self._cleanup, WEATHER: self._refresh})
        self.clients = clients if retention else ()
        self.last_retention: datetime | None = None
        if retention:
            self.worker.handlers.update(dict.fromkeys(OPERATIONS, retention))
        self.reminders = reminders
        if reminders:
            self.worker.handlers[REMINDER] = reminders.prepare
        self.cron = AsyncIOScheduler(timezone=LOCAL)
        self.boot = uuid4().hex
        self.last_cleanup: datetime | None = None
        self.last_weather: datetime | None = None

    async def _cleanup(self, job: Claim) -> None:
        await self.cleanup(self.clock())

    async def _refresh(self, job: Claim) -> None:
        campus = job.payload.get("campus")
        if not self.weather.key or campus not in COORDINATES:
            raise PermanentFailure()
        if not await self.weather.hourly(campus, refresh=True):
            raise RuntimeError("Forecast unavailable")

    async def tick(self) -> None:
        now = self.clock().astimezone(LOCAL)
        hour = now.replace(minute=0, second=0, microsecond=0)
        cleanup = hour.replace(hour=3)
        if cleanup > now:
            cleanup -= timedelta(days=1)
        if self.last_cleanup != cleanup:
            await self.worker.enqueue(Job(CLEANUP, f"{CLEANUP}:{cleanup.date()}", cleanup))
            self.last_cleanup = cleanup

        slot = hour.replace(minute=now.minute // 5 * 5)
        if self.clients and self.last_retention != slot:
            daily = hour.replace(hour=6)
            if daily > now:
                daily -= timedelta(days=1)
            for client in self.clients:
                if self.last_retention is None or self.last_retention < daily:
                    await self.worker.enqueue(
                        Job(
                            MAINTENANCE,
                            f"{MAINTENANCE}:{client}:{daily.date()}",
                            daily,
                            payload=dict(client=client),
                        )
                    )
                await self.worker.enqueue(
                    Job(
                        RETENTION_CLEANUP,
                        f"{RETENTION_CLEANUP}:{client}:{slot.isoformat()}",
                        slot,
                        payload=dict(client=client),
                    )
                )
            self.last_retention = slot

        if self.reminders and await self.reminders.plan(now):
            self.worker.wake.set()

        if not self.weather.key or self.last_weather == hour:
            return
        startup = self.last_weather is None
        if startup or 4 <= hour.hour <= 22:
            # A restarted process has an empty weather cache even in the same hour.
            slot = self.boot if startup else hour.isoformat()
            for campus in COORDINATES:
                await self.worker.enqueue(
                    Job(WEATHER, f"{WEATHER}:{slot}:{campus}", now, payload={"campus": campus})
                )
        self.last_weather = hour

    async def _safe_tick(self) -> None:
        try:
            await self.tick()
            if self.expire_deliveries:
                await self.expire_deliveries()
        except Exception as exc:
            structlog.get_logger().error("scheduler.failed", error_type=type(exc).__name__)

    def start(self) -> None:
        self.cron.add_job(
            self._safe_tick,
            "cron",
            minute="*",
            next_run_time=self.clock(),
            coalesce=True,
            max_instances=1,
            misfire_grace_time=60,
        )
        self.cron.start()
        self.worker.start()

    async def close(self) -> None:
        self.cron.shutdown(wait=False)
        await self.worker.close()
