import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.modules.retention import CLEANUP, MAINTENANCE, OPERATIONS, REQUEST, REQUEST_ALL

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db"),
]
ADMIN = "/v1/admin/retention/"
USER = "/v1/retention/"
HEAD = {"X-End-User-Id": "admin"}
OTHER = {"Authorization": "Bearer second"}


@pytest_asyncio.fixture
async def env(monkeypatch):
    client = uuid4().hex
    monkeypatch.setenv("CLIENT_TOKENS", json.dumps({client: "first", client + "-2": "second"}))
    monkeypatch.setenv("ADMIN_IDS", json.dumps({client: ["admin"]}))
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer first", "X-End-User-Id": "001"},
        ) as http,
    ):
        state = app.state
        async with state.engine.begin() as conn:
            for name in [client + "-2", client]:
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
                    text("INSERT INTO user_retention(user_id) VALUES (:id)"), dict(id=uid)
                )
        try:
            yield state, http, client, uid
        finally:
            async with state.engine.begin() as conn:
                for query in [
                    "DELETE FROM users WHERE client_id LIKE :c",
                    "DELETE FROM notification_deliveries WHERE client_id LIKE :c",
                    "DELETE FROM background_jobs WHERE payload->>'client' LIKE :c",
                    "DELETE FROM retention_receipts WHERE client_id LIKE :c",
                ]:
                    await conn.execute(text(query), dict(c=client + "%"))


async def row(state, uid):
    async with state.engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT * FROM user_retention WHERE user_id=:uid"), dict(uid=uid)
            )
        ).one_or_none()


async def submit(http, op):
    response = await http.post(ADMIN + op, headers=HEAD)
    assert response.status_code == 202, response.text
    return UUID(response.json()["data"]["job_id"])


async def execute(state, job):
    await state.retention.run(job)
    assert await state.jobs.store.finish(job, None, False) == "COMPLETED"


async def run(state, http, op):
    ident = await submit(http, op)
    (job,) = await state.jobs.store.claim(list(OPERATIONS), 1, 60)
    assert job.id == ident
    await execute(state, job)


async def claim(state, client):
    while frame := await state.deliveries.store.claim(client):
        if frame.event == REQUEST:
            return frame.data
        assert frame.event == "admin.report"
    raise AssertionError("No pending retention request")


def path(data):
    return f"/v1/deliveries/{data['delivery_id']}/result"


async def retry(state, data):
    async with state.engine.begin() as conn:
        await conn.execute(
            text("UPDATE notification_deliveries SET next_attempt_at=now() WHERE id=:id"),
            dict(id=data["delivery_id"]),
        )


async def test_round_order_scope_and_confirm(env):
    state, http, client, uid = env
    assert (await http.post(ADMIN + "request-all")).status_code == 403
    assert (await http.get(ADMIN + "stats", headers=HEAD)).json()["data"]["total"] == 1
    assert (await http.post(USER + "delete", json={})).status_code == 422
    await submit(http, "request-all")
    stale = (await row(state, uid)).request_id
    newest = await submit(http, "request-all")
    jobs = await state.jobs.store.claim([REQUEST_ALL], 2, 60)
    assert len(jobs) == 2
    for job in sorted(jobs, key=lambda job: job.id != newest):
        await execute(state, job)
    data = await claim(state, client)
    decision = dict(request_id=data["payload"]["request_id"])
    assert decision["request_id"] != str(stale)
    assert data["payload"]["expires_at"] is None
    assert (await http.post(USER + "delete", json=dict(request_id=str(stale)))).status_code == 409
    assert (await http.post(USER + "delete", headers=OTHER, json=decision)).status_code == 409
    assert (await http.post(USER + "confirm", json=decision)).status_code == 204
    kept = await row(state, uid)
    assert not any(
        (kept.request_id, kept.requested_at, kept.delivered_at, kept.expires_at, kept.request_batch)
    )
    assert (await http.post(USER + "delete", json=decision)).status_code == 409
    assert (
        await http.put(path(data), json=dict(status="DELIVERED", attempt_id=data["attempt_id"]))
    ).status_code == 404
    await run(state, http, "maintenance")
    assert (await row(state, uid)).request_id is None


async def test_offline_then_delayed_ack_and_expiry(env):
    state, http, client, uid = env
    async with state.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE user_retention SET last_confirmed_at=now()-interval '31 days' WHERE user_id=:uid"
            ),
            dict(uid=uid),
        )
    await run(state, http, "maintenance")
    async with state.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE user_retention SET requested_at=now()-interval '60 hours' WHERE user_id=:uid"
            ),
            dict(uid=uid),
        )
    await run(state, http, "cleanup")
    assert (await row(state, uid)).expires_at is None
    data = await claim(state, client)
    now = datetime.now(UTC)
    ack = dict(attempt_id=data["attempt_id"], status="DELIVERED")
    for stamp in [now + timedelta(hours=1), now - timedelta(days=5)]:
        assert (
            await http.put(path(data), json=dict(ack, delivered_at=stamp.isoformat()))
        ).status_code == 409
    delivered = now - timedelta(hours=1)
    ack["delivered_at"] = delivered.isoformat()
    for _ in range(2):
        assert (await http.put(path(data), json=ack)).status_code == 204
    pending = await row(state, uid)
    assert pending.delivered_at == delivered and pending.expires_at == delivered + timedelta(
        hours=48
    )
    await run(state, http, "cleanup")
    assert await row(state, uid)
    async with state.engine.begin() as conn:
        await conn.execute(
            text("""
            UPDATE user_retention SET delivered_at=now()-interval '49 hours',expires_at=now()-interval '1 hour'
            WHERE user_id=:uid
        """),
            dict(uid=uid),
        )
    assert (
        await http.post(USER + "confirm", json={"request_id": str(pending.request_id)})
    ).status_code == 409
    await run(state, http, "cleanup")
    assert not await row(state, uid)


async def test_blocked_evidence_and_duplicate_after_deletion(env):
    state, http, client, uid = env
    await run(state, http, "request-all")
    for count, code in [
        (1, "BOT_BLOCKED"),
        (1, "TIMEOUT"),
        (1, "RATE_LIMITED"),
        (2, "BOT_BLOCKED"),
        (3, "BOT_BLOCKED"),
    ]:
        data = await claim(state, client)
        ack = dict(attempt_id=data["attempt_id"], status="RETRYABLE_FAILURE", error=dict(code=code))
        responses = await asyncio.gather(*(http.put(path(data), json=ack) for _ in range(2)))
        assert [r.status_code for r in responses] == [204, 204]
        if count == 3:
            assert not await row(state, uid)
            assert (await http.put(path(data), headers=OTHER, json=ack)).status_code == 404
            assert (
                await http.put(path(data), json=dict(ack, error={"code": "TIMEOUT"}))
            ).status_code == 409
            break
        assert (await row(state, uid)).blocked_count == count
        if code == "BOT_BLOCKED":
            async with state.engine.connect() as conn:
                delay = await conn.scalar(
                    text("SELECT next_attempt_at-now() FROM notification_deliveries WHERE id=:id"),
                    dict(id=data["delivery_id"]),
                )
                assert 0 < (60 if count == 1 else 300) - delay.total_seconds() < 5
        await retry(state, data)


async def test_supersede_and_explicit_delete(env):
    state, http, client, uid = env
    await run(state, http, "request-all")
    old = await claim(state, client)
    await run(state, http, "request-all")
    assert (
        await http.put(path(old), json={"attempt_id": old["attempt_id"], "status": "DELIVERED"})
    ).status_code == 404
    new = await claim(state, client)
    assert (
        await http.put(path(new), json={"attempt_id": new["attempt_id"], "status": "DELIVERED"})
    ).status_code == 204
    assert (await row(state, uid)).expires_at
    ext = uuid4()
    async with state.engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO calendar_subscriptions(user_id,external_id) VALUES (:uid,:ext)"),
            dict(uid=uid, ext=ext),
        )
    assert (
        await http.post(USER + "delete", json={"request_id": new["payload"]["request_id"]})
    ).status_code == 204
    assert not await row(state, uid)
    async with state.engine.begin() as conn:
        assert not await conn.scalar(
            text("SELECT 1 FROM notification_deliveries WHERE client_id=:c AND recipient_id='001'"),
            dict(c=client),
        )
        assert (
            await conn.scalar(
                text("DELETE FROM caldera_cleanups WHERE external_id=:ext RETURNING action"),
                dict(ext=ext),
            )
            == "PAUSE"
        )
        assert (
            await conn.scalar(
                text("SELECT reason FROM user_deletion_logs WHERE subject_ref=:ref"),
                dict(ref=str(uid)),
            )
            == "RETENTION_DELETE"
        )


async def test_schedule_and_replay(env):
    state, http, client, uid = env
    scheduler = state.scheduler
    scheduler.clients = (client,)
    async with state.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE user_retention SET last_confirmed_at=now()-interval '31 days' WHERE user_id=:uid"
            ),
            dict(uid=uid),
        )
    await scheduler.tick()
    await scheduler.tick()
    jobs = await state.jobs.store.claim(list(OPERATIONS), 10, 60)
    assert sorted(j.kind for j in jobs) == [CLEANUP, MAINTENANCE]
    for job in jobs:
        await scheduler.worker.handlers[job.kind](job)
        await execute(state, job)
    assert await claim(state, client)
    assert not await state.deliveries.store.claim(client)


async def test_competing_decisions_are_serialized(env):
    state, http, client, uid = env
    await run(state, http, "request-all")
    data = await claim(state, client)
    body = {"request_id": data["payload"]["request_id"]}
    keep, delete = await asyncio.gather(
        http.post(USER + "confirm", json=body), http.post(USER + "delete", json=body)
    )
    assert sorted([keep.status_code, delete.status_code]) == [204, 409]
    assert bool(await row(state, uid)) == (keep.status_code == 204)
    assert (await http.post(USER + "delete", json=body)).status_code == 409
    async with state.engine.connect() as conn:
        count = await conn.scalar(
            text("SELECT count(*) FROM users WHERE client_id=:c"), dict(c=client)
        )
        assert count == int(keep.status_code == 204)


async def test_failure_is_not_block_or_delivery(env):
    state, http, client, uid = env
    await run(state, http, "request-all")
    data = await claim(state, client)
    ack = dict(
        attempt_id=data["attempt_id"],
        status="PERMANENT_FAILURE",
        error={"code": "RECIPIENT_UNREACHABLE"},
    )
    assert (await http.put(path(data), json=ack)).status_code == 204
    pending = await row(state, uid)
    assert (
        pending.blocked_count == 0 and pending.delivered_at is None and pending.expires_at is None
    )
    assert (await http.get(ADMIN + "stats", headers=HEAD)).json()["data"]["failed"] == 1
    await run(state, http, "maintenance")
    assert (await row(state, uid)).request_id == pending.request_id


async def test_new_round_resets_timer_and_block_evidence(env):
    state, http, client, uid = env
    await run(state, http, "request-all")
    old = await claim(state, client)
    assert (
        await http.put(path(old), json=dict(attempt_id=old["attempt_id"], status="DELIVERED"))
    ).status_code == 204
    assert (await row(state, uid)).expires_at
    await run(state, http, "request-all")
    current = await claim(state, client)
    assert not (await row(state, uid)).expires_at
    blocked = dict(
        attempt_id=current["attempt_id"], status="RETRYABLE_FAILURE", error=dict(code="BOT_BLOCKED")
    )
    assert (await http.put(path(current), json=blocked)).status_code == 204
    assert (await row(state, uid)).blocked_count == 1
    await run(state, http, "request-all")
    assert not (await row(state, uid)).blocked_count
    assert (await http.put(path(current), json=blocked)).status_code == 404
