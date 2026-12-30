import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.notifications import REMINDER, due_slots
from uth_core.modules.sessions import Provider, SessionError

SETTINGS = "/v1/notifications/settings"
MUTE = "/v1/notifications/schedules/mute"
MONDAY = datetime(2090, 1, 2, 19, tzinfo=SCHOOL_TZ)
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
pytestmark = pytest.mark.asyncio


async def test_slots():
    assert MONDAY.weekday() == 0
    for hour, until in [(5, 12), (12, 17), (17, 19)]:
        (slot,) = due_slots(MONDAY.replace(hour=hour, minute=14).astimezone(UTC))
        assert slot.target == MONDAY.date() and slot.expires.hour == until
    assert not due_slots(MONDAY.replace(minute=15))
    assert not due_slots(MONDAY.replace(hour=18))
    assert len(due_slots(MONDAY + timedelta(days=1))) == 1
    slots = due_slots(MONDAY)
    assert [s.source for s in slots] == ["portal", "deadlines"]
    assert slots[0].target == MONDAY.date() + timedelta(days=1)
    assert all(s.expires == MONDAY + timedelta(hours=5) for s in slots)


@pytest_asyncio.fixture
async def linked(monkeypatch):
    client = uuid4().hex
    monkeypatch.setenv("CLIENT_TOKENS", json.dumps({client: "first", "other": "second"}))
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("WEATHER_API_KEY", raising=False)
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer first", "X-End-User-Id": client},
        ) as http,
    ):
        state = app.state
        async with state.engine.begin() as conn:
            uid = await conn.scalar(
                text(
                    "INSERT INTO users(client_id,external_id) VALUES (:client,:client) RETURNING id"
                ),
                {"client": client},
            )
            await conn.execute(
                text(
                    "INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted) VALUES (:uid,'a','b')"
                ),
                {"uid": uid},
            )
            await conn.execute(
                text("INSERT INTO user_preferences(user_id) VALUES (:uid)"), {"uid": uid}
            )
        try:
            yield state, http, client, uid
        finally:
            async with state.engine.begin() as conn:
                await conn.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})
                await conn.execute(
                    text("DELETE FROM notification_deliveries WHERE client_id=:client"),
                    {"client": client},
                )


@db
async def test_settings(linked):
    _, http, _, _ = linked
    default = dict(schedule_enabled=True, deadline_enabled=True, schedule_muted_date=None)
    assert (await http.get(SETTINGS)).json()["data"] == default
    assert (await http.get(SETTINGS, headers={"Authorization": "Bearer second"})).status_code == 409
    assert (await http.get(SETTINGS, headers={"Authorization": "Bearer wrong"})).status_code == 401
    for bad in [{}, {"schedule_enabled": 1}, {"deadline_enabled": None}, {"date": "bad"}]:
        assert (await http.patch(SETTINGS, json=bad)).status_code == 422
    today = datetime.now(SCHOOL_TZ).date().isoformat()
    assert (await http.put(MUTE, json={"date": "2000-01-01"})).status_code == 422
    for _ in range(2):
        assert (await http.put(MUTE, json={"date": today})).status_code == 204
    result = await http.patch(SETTINGS, json=dict(deadline_enabled=False))
    assert result.json()["data"] == dict(default, deadline_enabled=False, schedule_muted_date=today)


async def run_jobs(state, uid):
    async with state.engine.begin() as conn:
        await conn.execute(
            text("UPDATE background_jobs SET run_at=now() WHERE user_id=:uid"), {"uid": uid}
        )
    jobs = await state.jobs.store.claim([REMINDER], 10, 60)
    for job in jobs:
        assert job.user_id == uid
        await state.jobs._execute(job)
    return jobs


@db
@pytest.mark.parametrize("failed", [False, True])
async def test_monday_offline_reconnect(linked, failed):
    state, http, client, uid = linked

    class School:
        async def schedule(self, user_id, target):
            assert target == MONDAY.date() + timedelta(days=1)
            return [{"tenMonHoc": "Toán"}]

        async def deadlines(self, user_id, provider, start, days, *, revision):
            assert start == MONDAY and days == 7
            if failed and provider == Provider.THNN:
                raise SessionError("UTH_TIMEOUT")
            return [{"id": 1, "timesort": int(start.timestamp()) + 3600}]

    state.deadlines.calendar = state.schedules.calendar = School()
    await state.preferences.settings(uid, mute=MONDAY.date())
    scheduler = state.scheduler
    scheduler.clock = lambda: MONDAY.replace(hour=17)
    await scheduler.tick()
    assert not await run_jobs(state, uid)
    scheduler.clock = lambda: MONDAY
    await scheduler.tick()
    scheduler.reminders.planned = None
    await scheduler.tick()
    jobs = await run_jobs(state, uid)
    assert len(jobs) == 2
    await http.patch(SETTINGS, json={"deadline_enabled": False})
    store = state.deliveries.store
    assert state.deliveries.connect(client)
    stream = state.deliveries.stream(client)
    try:
        assert await anext(stream) == b": connected\n\n"
        async with asyncio.timeout(3):
            frame = (await anext(stream)).decode()
        assert "event: schedule.reminder" in frame
        body = json.loads(frame.split("data: ")[1])
        assert body["trace_id"] in {j.trace_id for j in jobs}
        assert body["payload"]["classes"][0]["subject"] == "Toán"
        assert not body["payload"]["allow_mute"]
    finally:
        await stream.aclose()
        state.deliveries.disconnect(client)
    assert not await store.claim(client)
    await http.patch(SETTINGS, json={"deadline_enabled": True})
    item = await store.claim(client)
    assert item and item.event == "deadline.reminder"
    payload = item.data["payload"]
    assert payload["course"]["items"][0]["id"] == "1"
    assert payload["thnn"]["status"] == ("ERROR" if failed else "SUCCESS")
    assert not await store.claim(client)


@db
async def test_mute_before_and_after_publication(linked):
    state, _, client, uid = linked

    class School:
        async def schedule(self, user_id, target):
            if target == MONDAY.date():
                await state.preferences.settings(uid, mute=target)
            return []

    state.schedules.calendar = School()
    for day in [MONDAY, MONDAY + timedelta(days=1)]:
        assert await state.scheduler.reminders.plan(day.replace(hour=5))
        assert len(await run_jobs(state, uid)) == 1
        async with state.engine.connect() as conn:
            count = await conn.scalar(
                text("SELECT count(*) FROM notification_deliveries WHERE client_id=:client"),
                {"client": client},
            )
            assert count == int(day != MONDAY)
        await state.preferences.settings(uid, mute=day.date())
        assert not await state.deliveries.store.claim(client)


@db
async def test_lost_lease_and_removed_account(linked):
    state, _, client, uid = linked
    calls = []

    class School:
        async def schedule(self, user_id, target):
            calls.append(user_id)
            async with state.engine.begin() as conn:
                await conn.execute(
                    text("""
                    UPDATE background_jobs SET lease_until=now()-interval '1 minute'
                    WHERE user_id=:uid AND status='PROCESSING'
                """),
                    {"uid": uid},
                )
            return []

    state.schedules.calendar = School()
    assert await state.scheduler.reminders.plan(MONDAY.replace(hour=5))
    await run_jobs(state, uid)
    assert calls == [uid]
    assert not await state.deliveries.store.claim(client)
    async with state.engine.begin() as conn:
        await conn.execute(text("DELETE FROM school_accounts WHERE user_id=:uid"), {"uid": uid})
    assert len(await run_jobs(state, uid)) == 1
    assert calls == [uid]
    assert not await state.deliveries.store.claim(client)


@db
async def test_telegram_ack_with_real_core(linked):
    from unittest.mock import AsyncMock

    from uth_core.modules.delivery import Delivery
    from uth_telegram.client import Core, Journal
    from uth_telegram.events import Consumer
    from uth_telegram.flows import Flows
    from uth_telegram.transport import Frontend

    state, http, client, _ = linked
    event = Delivery(client, "42", "admin.broadcast", {"content": "Test"}, "telegram-ack")
    ident = await state.deliveries.store.enqueue(event)
    frame = await state.deliveries.store.claim(client)
    journal = Journal(":memory:")
    # Match the frontend's /v1/ base URL, without a network connection.
    http.base_url = "http://test/v1/"
    front = Frontend(AsyncMock(), Flows(Core(http), journal, False))
    await Consumer(front).deliver(frame.event, frame.data)
    async with state.engine.begin() as conn:
        assert (
            await conn.scalar(
                text("SELECT status FROM notification_deliveries WHERE id=:id"), dict(id=ident)
            )
            == "DELIVERED"
        )
    journal.db.close()
