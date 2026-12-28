import asyncio
import json
import os
import socket
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
import uvicorn
from asgi_lifespan import LifespanManager
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.infrastructure.database import create_database
from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.modules.delivery import MAX_ATTEMPTS, MAX_PENDING_ACKS, Delivery

pytestmark = pytest.mark.asyncio
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
STREAM = "/v1/events/stream"
AUTH = {"Authorization": "Bearer first", "Accept": "text/event-stream"}


def notice(client, **kw):
    return Delivery(client, "001", "admin.broadcast", {"content": "Chào\nnhé"}, uuid4().hex, **kw)


def config(monkeypatch):
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first","other":"second"}')
    if os.getenv("UTH_TEST_DB") != "1":
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    return create_app()


@pytest_asyncio.fixture
async def store():
    engine = create_database(os.environ["DATABASE_URL"])
    try:
        yield PostgresDeliveries(engine)
    finally:
        await engine.dispose()


async def test_validation(monkeypatch):
    app = config(monkeypatch)
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        assert (await http.get(STREAM)).status_code == 401
        path = f"/v1/deliveries/{uuid4()}/result"
        success = {"status": "DELIVERED", "attempt_id": str(uuid4())}
        assert (await http.put(path, json=success)).status_code == 401
        http.headers.update(AUTH)
        assert (await http.get(STREAM, headers={"Accept": "application/json"})).status_code == 406
        for bad in (
            {"status": "DELIVERED"},
            dict(success, error={}),
            dict(success, status="RETRYABLE_FAILURE"),
            dict(success, status="PERMANENT_FAILURE", error={"code": "INVALID", "extra": "data"}),
            dict(success, status="RETRYABLE_FAILURE", error={"code": "LIMIT", "retry_after": True}),
        ):
            assert (await http.put(path, json=bad)).status_code == 422
        with pytest.raises(ValueError):
            await app.state.deliveries.enqueue(
                Delivery("local", "001", "admin.broadcast", {}, "bad")
            )
        with pytest.raises(ValueError):
            await app.state.deliveries.enqueue(Delivery("local", "001", "bad\nevent", {}, "bad"))


async def row(store, ident):
    async with store.engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT * FROM notification_deliveries WHERE id=:id"), {"id": ident}
            )
        ).one()


async def advance(store, ident, column="lease_until"):
    assert column in {"lease_until", "next_attempt_at", "expires_at"}
    async with store.engine.begin() as conn:
        await conn.execute(
            text(
                f"UPDATE notification_deliveries SET {column}=now()-interval '1 second' WHERE id=:id"
            ),
            {"id": ident},
        )


@db
async def test_retries_and_expiry(store):
    client = uuid4().hex
    expired = await store.enqueue(
        notice(client, expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    assert await store.claim(client) is None
    await store.expire()
    assert (await row(store, expired)).status == "EXPIRED"
    delivery = notice(client)
    ident = await store.enqueue(delivery)
    assert not await store.enqueue(delivery)
    frame = await store.claim(client)
    ack = {
        "status": "RETRYABLE_FAILURE",
        "attempt_id": frame.data["attempt_id"],
        "error": {"code": "RATE_LIMITED", "retry_after": 30},
    }
    assert await store.acknowledge(client, ident, ack) == "accepted"
    pending = await row(store, ident)
    assert (
        pending.status == "RETRY_WAIT"
        and pending.next_attempt_at >= pending.created_at + timedelta(seconds=30)
    )
    assert await store.acknowledge(client, ident, ack) == "duplicate"
    assert await store.acknowledge(client, ident, dict(ack, error={"code": "OTHER"})) == "conflict"
    assert not await store.claim(client)
    for _attempt in range(2, MAX_ATTEMPTS + 1):
        await advance(store, ident, "next_attempt_at")
        frame = await store.claim(client)
        assert await store.acknowledge(client, ident, ack) == "conflict"
        ack["attempt_id"] = frame.data["attempt_id"]
        assert await store.acknowledge(client, ident, ack) == "accepted"
    assert (await row(store, ident)).status == "FAILED"
    assert await store.acknowledge(client, ident, ack) == "duplicate"
    ident = await store.enqueue(notice(client))
    frame = await store.claim(client)
    await advance(store, ident, "expires_at")
    assert (
        await store.acknowledge(
            client, ident, {"status": "DELIVERED", "attempt_id": frame.data["attempt_id"]}
        )
        == "conflict"
    )
    assert (await row(store, ident)).status == "EXPIRED"


@db
async def test_backpressure_and_ack_race(store):
    client = uuid4().hex
    async with store.engine.begin() as conn:
        for _ in range(MAX_PENDING_ACKS + 1):
            await store.insert(conn, notice(client))
    frames = [await store.claim(client) for _ in range(MAX_PENDING_ACKS)]
    assert all(frames) and not await store.claim(client)
    data = frames[0].data
    ident = UUID(data["delivery_id"])
    ack = {
        "status": "PERMANENT_FAILURE",
        "attempt_id": data["attempt_id"],
        "error": {"code": "INVALID"},
    }
    results = await asyncio.gather(*(store.acknowledge(client, ident, ack) for _ in range(3)))
    assert sorted(results) == ["accepted", "duplicate", "duplicate"]
    assert (await row(store, ident)).status == "FAILED"
    assert (await store.claim(client)).stream_id > frames[-1].stream_id


async def read_event(lines):
    async with asyncio.timeout(4):
        while (line := await anext(lines)).startswith(":") or not line:
            pass
        assert line.startswith("id: ")
        assert await anext(lines) == "event: admin.broadcast"
        data = json.loads((await anext(lines)).removeprefix("data: "))
        assert await anext(lines) == ""
        return line, data


@db
async def test_socket_reconnect_and_ack(monkeypatch, store):
    app = config(monkeypatch)
    other = await store.enqueue(notice("other"))
    ident = await store.enqueue(notice("local"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=1)
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
            service = app.state.deliveries
            service.poll = 0.03
            service.heartbeat = 0.05
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", headers=AUTH, trust_env=False
            ) as http:
                async with http.stream("GET", STREAM) as first:
                    assert first.status_code == 200 and first.headers["cache-control"] == "no-cache"
                    assert first.headers["content-type"].startswith("text/event-stream")
                    lines = first.aiter_lines()
                    stream_id, old = await read_event(lines)
                    assert old["delivery_id"] == str(ident) and old["recipient_id"] == "001"
                    assert old["payload"]["content"] == "Chào\nnhé"
                    assert await anext(lines) == ": heartbeat"
                    assert (await http.get(STREAM)).status_code == 409
                async with asyncio.timeout(3):
                    for _ in range(300):
                        if "local" not in service._streams:
                            break
                        await asyncio.sleep(0.01)
                await advance(store, ident)
                async with http.stream(
                    "GET", STREAM, headers={"Last-Event-ID": "99999999"}
                ) as second:
                    new_id, new = await read_event(second.aiter_lines())
                    assert stream_id == new_id and new["attempt_id"] != old["attempt_id"]
                    path = f"/v1/deliveries/{ident}/result"
                    ack = {"status": "DELIVERED", "attempt_id": new["attempt_id"]}
                    assert (
                        await http.put(path, json=ack, headers={"Authorization": "Bearer second"})
                    ).status_code == 404
                    assert (
                        await http.put(path, json=dict(ack, attempt_id=old["attempt_id"]))
                    ).status_code == 409
                    for _ in range(2):
                        response = await http.put(path, json=ack)
                        assert response.status_code == 204 and response.content == b""
                    assert (await row(store, ident)).delivered_at
                    assert (await row(store, other)).status == "PENDING"
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 6)


@db
async def test_no_ack_exhausts_leases(store):
    client = uuid4().hex
    ident = await store.enqueue(notice(client))
    for _ in range(MAX_ATTEMPTS):
        assert await store.claim(client)
        assert not await store.claim(client)
        await advance(store, ident)
    assert not await store.claim(client)
    await store.expire()
    assert (await row(store, ident)).status == "FAILED"
