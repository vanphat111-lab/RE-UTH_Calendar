import json
import os
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.modules.admin import OPERATIONS
from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.notifications import Slot

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db"),
]
HEAD = {"X-End-User-Id": "admin"}
OTHER = {"Authorization": "Bearer other"}
BASE = "/v1/admin/"


@pytest_asyncio.fixture
async def env(monkeypatch):
    client = uuid4().hex
    monkeypatch.setenv("CLIENT_TOKENS", json.dumps({client: "token", client + "2": "other"}))
    monkeypatch.setenv("ADMIN_IDS", json.dumps({client: ["admin", "second"]}))
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("WEATHER_API_KEY", "test")
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer token", "X-End-User-Id": "001"},
        ) as http,
    ):
        state = app.state
        async with state.engine.begin() as conn:
            for name in (client, client + "2"):
                uid = await conn.scalar(
                    text("INSERT INTO users(client_id,external_id) VALUES (:c,'001') RETURNING id"),
                    dict(c=name),
                )
                await conn.execute(
                    text(
                        "INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted) VALUES (:id,'a','b')"
                    ),
                    dict(id=uid),
                )
                await conn.execute(
                    text("INSERT INTO user_preferences(user_id) VALUES (:id)"), dict(id=uid)
                )
        try:
            yield state, http, client
        finally:
            async with state.engine.begin() as conn:
                for sql in [
                    "DELETE FROM users WHERE client_id LIKE :c",
                    "DELETE FROM notification_deliveries WHERE client_id LIKE :c",
                    "DELETE FROM background_jobs WHERE payload->>'client' LIKE :c",
                ]:
                    await conn.execute(text(sql), dict(c=client + "%"))


async def claim(state, http, path, body=None):
    result = await http.post(BASE + path, headers=HEAD, json=body)
    assert result.status_code == 202, result.text
    (job,) = await state.jobs.store.claim(list(OPERATIONS), 1, 60)
    assert str(job.id) == result.json()["data"]["job_id"]
    return job


async def test_permissions_and_stats(env):
    state, http, client = env
    for headers in ({}, HEAD | OTHER):
        assert (await http.get(BASE + "stats", headers=headers)).status_code == 403
        for op in ("broadcasts", "scans/portal", "scans/deadlines", "weather/refresh"):
            assert (
                await http.post(BASE + op, headers=headers, json={"content": "test"})
            ).status_code == 403
    result = await http.get(BASE + "stats", headers=HEAD)
    assert result.json()["data"] == dict(
        total=1, registered=1, schedule_enabled=1, deadline_enabled=1, retention_pending=0
    )
    assert (
        await http.post(BASE + "broadcasts", headers=HEAD, json={"content": " "})
    ).status_code == 422
    assert not await state.jobs.store.claim(list(OPERATIONS), 1, 60)


async def test_feedback(env):
    state, http, client = env
    for invalid in [{"message": " "}, {"message": "hi", "sender_id": "spoof"}]:
        assert (await http.post("/v1/feedback", json=invalid)).status_code == 422
    assert (
        await http.post("/v1/feedback", json={"message": "hi"}, headers=OTHER)
    ).status_code == 503
    assert (await http.post("/v1/feedback", json={"message": " hi "})).status_code == 202
    for name in ("admin", "second"):
        item = await state.admin.outbox.claim(client)
        assert item.event == "admin.feedback" and item.data["recipient_id"] == name
        assert item.data["payload"] == dict(message="hi", sender_id="001")
    assert not await state.admin.outbox.claim(client + "2")


async def test_broadcast_recovery_and_ack(env):
    state, http, client = env
    async with state.engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO users(client_id,external_id) VALUES (:c,'002')"), dict(c=client)
        )
    old = await claim(state, http, "broadcasts", {"content": "Tin"})
    async with state.engine.begin() as conn:
        await conn.execute(
            text("UPDATE background_jobs SET lease_until=now()-interval '1 second' WHERE id=:id"),
            dict(id=old.id),
        )
    (job,) = await state.jobs.store.claim(list(OPERATIONS), 1, 60)
    await state.admin.run(old)
    assert not await state.admin.outbox.claim(client)
    await state.jobs.handlers[job.kind](job)
    await state.admin.run(job)
    recipients = set()
    for _ in range(2):
        item = await state.admin.outbox.claim(client)
        assert item.event == "admin.broadcast" and item.data["payload"] == {"content": "Tin"}
        recipients.add(item.data["recipient_id"])
        response = await http.put(
            f"/v1/deliveries/{item.data['delivery_id']}/result",
            json=dict(
                attempt_id=item.data["attempt_id"],
                status="PERMANENT_FAILURE",
                error=dict(code="RECIPIENT_UNREACHABLE"),
            ),
        )
        assert response.status_code == 204
    assert recipients == {"001", "002"}
    report = await state.admin.outbox.claim(client)
    assert report.event == "admin.report" and report.data["payload"]["succeeded"] == 2
    assert report.data["recipient_id"] == "admin"
    assert not await state.admin.outbox.claim(client)
    assert not await state.admin.outbox.claim(client + "2")


async def test_scans(env):
    state, http, client = env
    for path, sources in [
        ("portal", {"portal"}),
        ("deadlines", {"course", "thnn"}),
        ("portal", set()),
        ("deadlines", set()),
    ]:
        job = await claim(state, http, "scans/" + path)
        await state.admin.run(job)
        async with state.engine.begin() as conn:
            rows = await conn.execute(
                text("SELECT payload FROM background_jobs WHERE payload->>'batch'=:batch"),
                dict(batch=str(job.id)),
            )
            assert sorted(r.payload["source"] for r in rows) == sorted(sources)
            if path == "deadlines":
                await conn.execute(
                    text(
                        """UPDATE user_preferences SET schedule_muted_date=(now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date,deadline_notifications=false WHERE user_id IN (SELECT id FROM users WHERE client_id=:c)"""
                    ),
                    dict(c=client),
                )
        report = await state.admin.outbox.claim(client)
        assert report.data["payload"]["total"] == len(sources)
    now = datetime(2026, 12, 30, 19, tzinfo=SCHOOL_TZ)
    manual = Slot(now, "portal", "batch")
    assert manual.target == now.date() and manual.expires.hour == 0
    assert manual.key != Slot(now, "portal").key


async def test_weather_partial(env, monkeypatch):
    state, http, client = env

    async def hourly(campus, *, refresh):
        assert refresh
        if campus == "CS2":
            raise TimeoutError()
        return {"ok": True}

    monkeypatch.setattr(state.admin.weather, "hourly", hourly)
    job = await claim(state, http, "weather/refresh")
    await state.admin.run(job)
    item = await state.admin.outbox.claim(client)
    assert item.data["payload"] == dict(
        job_id=str(job.id), operation=job.kind, status="PARTIAL", total=3, succeeded=2, failed=1
    )


async def test_rollback_before_report(env, monkeypatch):
    state, http, client = env
    job = await claim(state, http, "broadcasts", {"content": "test"})

    async def unavailable(*args):
        raise RuntimeError()

    with monkeypatch.context() as patch:
        patch.setattr(state.admin.outbox, "insert", unavailable)
        with pytest.raises(RuntimeError):
            await state.admin.run(job)
    assert not await state.admin.outbox.claim(client)
    await state.admin.run(job)
    assert (await state.admin.outbox.claim(client)).event == "admin.broadcast"
    assert (await state.admin.outbox.claim(client)).event == "admin.report"


async def test_missing_providers(env, monkeypatch):
    state, http, _ = env
    monkeypatch.setattr(state.settings, "weather_api_key", None)
    monkeypatch.setattr(state, "uth_calendar", None)
    for path in ("weather/refresh", "scans/portal", "scans/deadlines"):
        assert (await http.post(BASE + path, headers=HEAD)).status_code == 503
    assert not await state.jobs.store.claim(list(OPERATIONS), 1, 60)
