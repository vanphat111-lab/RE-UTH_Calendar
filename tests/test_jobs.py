import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from sqlalchemy import text

from uth_core.application.jobs import Worker
from uth_core.bootstrap.app import create_app
from uth_core.infrastructure.database import create_database
from uth_core.infrastructure.jobs import PostgresJobs
from uth_core.infrastructure.scheduler import CLEANUP, LOCAL, WEATHER, Scheduler
from uth_core.integrations.weather import WeatherApi
from uth_core.modules.jobs import Claim, Job, PermanentFailure

pytestmark = pytest.mark.asyncio
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")


@pytest_asyncio.fixture
async def store() -> AsyncIterator[PostgresJobs]:
    engine = create_database(os.environ["DATABASE_URL"])
    try:
        yield PostgresJobs(engine)
    finally:
        await engine.dispose()


async def state(store: PostgresJobs, key: str):
    async with store.engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT * FROM background_jobs WHERE deduplication_key=:key"), {"key": key}
            )
        ).one()


async def expire(store: PostgresJobs, key: str) -> None:
    async with store.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE background_jobs SET lease_until=now()-interval '1 second' WHERE deduplication_key=:key"
            ),
            {"key": key},
        )


@db
async def test_ownership_and_recovery(store: PostgresJobs) -> None:
    kind = uuid4().hex
    now = datetime.now(UTC)
    job = Job(kind, kind, now, max_attempts=2)
    async with store.engine.begin() as conn:
        assert await store.insert(conn, job)
        assert not await store.claim([kind], 1, 60)
    assert not await store.enqueue(job)
    await store.enqueue(Job(kind, kind + "future", now + timedelta(hours=1)))
    claims = await asyncio.gather(*(store.claim([kind], 1, 60) for _ in range(4)))
    (first,) = [c for batch in claims for c in batch]
    assert first.attempts == 1
    await expire(store, kind)
    assert await store.finish(first, None, False) is None
    (second,) = await store.claim([kind], 1, 60)
    assert first.id == second.id and second.attempts == 2
    assert await store.finish(first, "stale", True) is None
    await expire(store, kind)
    assert not await store.claim([kind], 1, 60)
    row = await state(store, kind)
    assert row.status == "FAILED" and row.last_error == "LEASE_EXPIRED"
    assert row.completed_at and not row.lease_until


@db
async def test_worker_retry_and_isolation(
    store: PostgresJobs, capsys: pytest.CaptureFixture[str]
) -> None:
    kind = uuid4().hex

    async def handle(job: Claim) -> None:
        if job.payload["mode"] == "retry":
            raise RuntimeError("private-value")
        if job.payload["mode"] == "invalid":
            raise PermanentFailure("private-value")

    worker = Worker(store, {kind: handle})
    for mode in ("retry", "invalid", "ok"):
        await worker.enqueue(
            Job(kind, kind + mode, datetime.now(UTC), payload={"mode": mode}, max_attempts=2)
        )
    assert await worker.batch() == 3
    assert (await state(store, kind + "ok")).status == "COMPLETED"
    assert (await state(store, kind + "invalid")).status == "FAILED"
    retry = await state(store, kind + "retry")
    assert retry.status == "PENDING" and retry.run_at > retry.created_at
    assert retry.last_error == "RuntimeError" and retry.completed_at is None
    assert await worker.batch() == 0
    async with store.engine.begin() as conn:
        await conn.execute(
            text("UPDATE background_jobs SET run_at=now() WHERE id=:id"), {"id": retry.id}
        )
    assert await worker.batch() == 1
    assert (await state(store, kind + "retry")).status == "FAILED"
    assert "private-value" not in capsys.readouterr().out


@db
async def test_restart_without_wakeup_and_cancel(store: PostgresJobs) -> None:
    kind = uuid4().hex
    started = asyncio.Event()

    async def hang(job: Claim) -> None:
        started.set()
        await asyncio.Event().wait()

    async def ok(job: Claim) -> None:
        assert job.attempts == 2

    worker = Worker(store, {kind: hang}, poll_seconds=0.05)
    worker.start()
    try:
        await asyncio.sleep(0.02)
        # Simulate a committed insert without an in-memory wakeup.
        await store.enqueue(Job(kind, kind, datetime.now(UTC)))
        await asyncio.wait_for(started.wait(), 3)
    finally:
        await worker.close(grace=0.01)
    assert worker.task and worker.task.done()
    assert (await state(store, kind)).status == "PROCESSING"
    await expire(store, kind)
    restarted = Worker(store, {kind: ok})
    assert await restarted.batch() == 1
    assert (await state(store, kind)).status == "COMPLETED"


async def test_cron_slots_and_weather() -> None:
    now = datetime(2026, 12, 30, 2, 59, tzinfo=LOCAL)
    jobs = []
    calls = []

    class Fake:
        async def enqueue(self, job):
            jobs.append(job)
            return True

        async def claim(self, kinds, limit, lease_seconds):
            raise AssertionError

        async def finish(self, claim, error, retry):
            raise AssertionError

    async def cleanup(instant):
        calls.append(instant)
        return 0

    def forecast(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["q"])
        return httpx.Response(
            200,
            json={
                "forecast": {
                    "forecastday": [
                        {
                            "hour": [
                                {
                                    "time": "2026-12-30 04:00",
                                    "temp_c": 27,
                                    "condition": {"text": "Mưa"},
                                }
                            ]
                        }
                    ]
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(forecast)) as http:
        weather = WeatherApi(http, "test")
        scheduler = Scheduler(Fake(), cleanup, weather, lambda: now)
        await scheduler.tick()
        await scheduler.tick()
        assert [job.kind for job in jobs] == [CLEANUP, WEATHER, WEATHER, WEATHER]
        assert jobs[0].run_at == datetime(2026, 12, 29, 3, tzinfo=LOCAL)
        now += timedelta(minutes=1)
        await scheduler.tick()
        assert jobs[-1].kind == CLEANUP and len(jobs) == 5
        for hour in (4, 5, 22, 23):
            now = now.replace(hour=hour)
            await scheduler.tick()
        assert len(jobs) == 14 and len({j.key for j in jobs}) == 14
        for job in jobs:
            await scheduler.worker.handlers[job.kind](
                Claim(uuid4(), job.kind, None, job.payload, job.trace_id, 1, now)
            )
        assert calls.count(now) == 2 and len(calls) == 14
        assert (await weather.hourly("CS1"))["2026-12-30 04:00"].temperature == 27
        assert len(calls) == 14
        jobs.clear()
        disabled = Scheduler(Fake(), cleanup, WeatherApi(http, None), lambda: now)
        await disabled.tick()
        assert [j.kind for j in jobs] == [CLEANUP]


@db
async def test_lifespan_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBS_ENABLED", "true")
    monkeypatch.delenv("WEATHER_API_KEY", raising=False)
    done = asyncio.Event()
    original = PostgresJobs.finish

    async def signal(self, claim, error, retry):
        status = await original(self, claim, error, retry)
        if status == "COMPLETED" and claim.kind == CLEANUP:
            done.set()
        return status

    monkeypatch.setattr(PostgresJobs, "finish", signal)
    app = create_app()
    async with LifespanManager(app):
        scheduler = app.state.scheduler
        assert scheduler.cron.running
        await asyncio.wait_for(done.wait(), 5)
        key = f"{CLEANUP}:{scheduler.last_cleanup.date()}"
        assert (await state(app.state.jobs.store, key)).status == "COMPLETED"
    assert not scheduler.cron.running and app.state.jobs.task.done()


@db
async def test_rollback_user_delete_and_locked_row(store: PostgresJobs) -> None:
    key = uuid4().hex
    now = datetime.now(UTC)
    async with store.engine.connect() as conn:
        await store.insert(conn, Job(key, key, now))
        await conn.rollback()
    assert not await store.claim([key], 1, 60)
    async with store.engine.begin() as conn:
        uid = await conn.scalar(
            text("INSERT INTO users(client_id,external_id) VALUES ('job-test',:id) RETURNING id"),
            {"id": key},
        )
        await store.insert(conn, Job(key, key, now, user_id=uid))
    async with store.engine.begin() as conn:
        await conn.execute(
            text("SELECT id FROM background_jobs WHERE deduplication_key=:key FOR UPDATE"),
            {"key": key},
        )
        async with asyncio.timeout(2):
            assert not await store.claim([key], 1, 60)
    (claim,) = await store.claim([key], 1, 60)
    async with store.engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE id=:id"), {"id": uid})
    assert await store.finish(claim, None, False) is None
    assert not await store.claim([key], 1, 60)
