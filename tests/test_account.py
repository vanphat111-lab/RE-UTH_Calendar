import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.modules.sessions import Credentials, Provider, RateLimited, Session, SessionError
from uth_core.modules.users import Access, Identity

PATH = "/v1/account"
A = {"username": "001", "password": "private-value"}
B = {"username": "002", "password": "another-password"}
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
pytestmark = pytest.mark.asyncio


class FakePortal:
    def __init__(self) -> None:
        self.calls = 0
        self.barrier: asyncio.Barrier | None = None

    async def login(self, user_id: int, provider: Provider, credentials: Credentials) -> Session:
        self.calls += 1
        assert credentials.external_id
        if self.barrier:
            await asyncio.wait_for(self.barrier.wait(), 5)
        if credentials.password == "bad":
            raise SessionError("INVALID_CREDENTIALS")
        if credentials.password == "limited":
            raise RateLimited(60)
        return Session(
            provider,
            f"fixture{self.calls}.eyJleHAiOjQxMDI0NDQ4MDB9.example",
            datetime(2100, 1, 1, tzinfo=UTC),
        )


@pytest_asyncio.fixture
async def api(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[FastAPI, AsyncClient, Fernet]]:
    if os.getenv("UTH_TEST_DB") != "1":
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    key = Fernet.generate_key()
    monkeypatch.setenv("ENCRYPTION_KEY", key.decode())
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first","other":"second"}')
    app = create_app()
    async with (
        LifespanManager(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer first", "X-End-User-Id": uuid4().hex},
        ) as client,
    ):
        fake = FakePortal()
        app.state.accounts.login = fake
        app.state.sessions.client = fake
        yield app, client, Fernet(key)


async def test_input_and_auth(api) -> None:
    app, client, _ = api

    class Users:
        async def consume(self, user: Identity) -> Access:
            return Access(1, 0)

    app.state.users = Users()
    assert (await client.get(PATH, headers={"Authorization": "Bearer unknown"})).status_code == 401
    for invalid in ({**A, "username": " "}, {**A, "password": ""}, {**A, "extra": 1}):
        response = await client.put(PATH, json=invalid)
        assert response.status_code == 422 and "private-value" not in response.text
    app.state.accounts.sessions = None
    assert (await client.put(PATH, json=A)).json()["code"] == "UTH_NOT_CONFIGURED"
    assert app.state.accounts.login.calls == 0
    assert set(app.openapi()["paths"][PATH]) == {"get", "put", "delete"}


@db
async def test_link_update_and_replace(api) -> None:
    app, client, cipher = api
    subject = client.headers["X-End-User-Id"]
    engine = app.state.engine
    assert (await client.get(PATH)).json()["data"] == {"registered": False, "updated_at": None}
    linked = await client.put(PATH, json=A)
    assert linked.status_code == 200 and linked.json()["data"]["registered"]
    assert linked.json()["meta"]["trace_id"] == linked.headers["x-trace-id"]
    assert "private-value" not in linked.text and "fixture" not in linked.text
    async with engine.begin() as conn:
        uid = await conn.scalar(
            text("SELECT id FROM users WHERE external_id=:subject"), {"subject": subject}
        )
        await conn.execute(
            text("UPDATE user_preferences SET schedule_notifications=false WHERE user_id=:uid"),
            {"uid": uid},
        )
        await conn.execute(text("UPDATE users SET spam_violations=1 WHERE id=:uid"), {"uid": uid})
        await conn.execute(
            text("""
            INSERT INTO completed_deadlines(user_id,source,external_id,expires_at)
            VALUES (:uid,'course','task',now())
        """),
            {"uid": uid},
        )
        await conn.execute(
            text("""
            INSERT INTO background_jobs(id,user_id,type,payload,status,deduplication_key,max_attempts,run_at,trace_id)
            VALUES (gen_random_uuid(),:uid,'test','{}','PENDING',:subject,1,now(),'trace')
        """),
            {"uid": uid, "subject": subject},
        )
        await conn.execute(
            text("""
            INSERT INTO notification_deliveries(id,client_id,recipient_id,event_type,payload,deduplication_key,status,trace_id)
            SELECT gen_random_uuid(),c,:subject,'test','{}',:subject,'PENDING','trace'
            FROM unnest(ARRAY['local','other']) c
        """),
            {"subject": subject},
        )
    first = await app.state.sessions.get(uid, Provider.PORTAL)
    assert app.state.accounts.login.calls == 1
    invalid = await client.put(PATH, json={**B, "password": "bad"})
    assert invalid.status_code == 422 and invalid.json()["code"] == "INVALID_CREDENTIALS"
    assert (await client.get(PATH)).json()["data"] == linked.json()["data"]
    assert await app.state.sessions.get(uid, Provider.PORTAL) == first
    updated = await client.put(PATH, json={**A, "password": "new-password"})
    assert updated.status_code == 200 and updated.json()["data"] != linked.json()["data"]
    assert await app.state.sessions.get(uid, Provider.PORTAL) != first
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("""
            SELECT password_encrypted,session_encrypted,schedule_notifications
            FROM school_accounts JOIN school_sessions USING(user_id)
            JOIN user_preferences USING(user_id) WHERE user_id=:uid
        """),
                {"uid": uid},
            )
        ).one()
        assert cipher.decrypt(row.password_encrypted) == b"new-password"
        assert cipher.decrypt(row.session_encrypted).startswith(b"fixture3.")
        assert not row.schedule_notifications
    assert (await client.put(PATH, json=B)).status_code == 200
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("""
            SELECT u.id,spam_violations,spam_windows,schedule_notifications,username_encrypted
            FROM users u JOIN school_accounts a ON a.user_id=u.id
            JOIN user_preferences p ON p.user_id=u.id JOIN user_retention r ON r.user_id=u.id
            WHERE u.external_id=:subject
        """),
                {"subject": subject},
            )
        ).one()
        assert row.id != uid and row.spam_violations == 1 and row.spam_windows["minute"][0] == 6
        assert row.schedule_notifications and cipher.decrypt(row.username_encrypted) == b"002"
        for table in ("background_jobs", "completed_deadlines", "school_sessions"):
            assert not await conn.scalar(
                text(f"SELECT 1 FROM {table} WHERE user_id=:uid"), {"uid": uid}
            )
        assert (
            await conn.scalar(
                text("SELECT client_id FROM notification_deliveries WHERE recipient_id=:s"),
                {"s": subject},
            )
            == "other"
        )
        assert (
            await conn.scalar(
                text("SELECT reason FROM user_deletion_logs WHERE subject_ref=:ref"),
                {"ref": str(uid)},
            )
            == "ACCOUNT_REPLACED"
        )
    with pytest.raises(SessionError, match="ACCOUNT_NOT_LINKED"):
        await app.state.sessions.get(uid, Provider.PORTAL)


@db
async def test_calendar_and_separate_users(api) -> None:
    app, client, _ = api
    assert (await client.put(PATH, json=A)).status_code == 200
    other = {"Authorization": "Bearer second"}
    assert not (await client.get(PATH, headers=other)).json()["data"]["registered"]
    assert (await client.put(PATH, json=A, headers=other)).status_code == 200
    async with app.state.engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO calendar_subscriptions(user_id,external_id)
            SELECT id,gen_random_uuid() FROM users WHERE external_id=:subject AND client_id='local'
        """),
            {"subject": client.headers["X-End-User-Id"]},
        )
    conflict = await client.put(PATH, json=B)
    assert conflict.status_code == 409 and conflict.json()["code"] == "CALENDAR_LINKED"
    assert (await client.put(PATH, json=A)).status_code == 200
    assert (await client.put(PATH, json=B, headers=other)).status_code == 200


@db
async def test_racing_writes_and_provider_limit(api) -> None:
    app, client, _ = api
    limited = await client.put(PATH, json={**A, "password": "limited"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    assert limited.json()["code"] == "UTH_RATE_LIMITED"
    app.state.accounts.login.barrier = asyncio.Barrier(2)
    results = await asyncio.gather(client.put(PATH, json=A), client.put(PATH, json=B))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert next(r for r in results if r.status_code == 409).json()["code"] == "ACCOUNT_CHANGED"


@db
async def test_replacement_rolls_back_after_user_deletion(
    api, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, _ = api
    subject = client.headers["X-End-User-Id"]
    first = await client.put(PATH, json=A)
    assert first.status_code == 200
    async with app.state.engine.connect() as conn:
        uid = await conn.scalar(
            text("SELECT id FROM users WHERE client_id='local' AND external_id=:subject"),
            {"subject": subject},
        )
    original = await app.state.sessions.get(uid, Provider.PORTAL)
    cipher = app.state.accounts.store.cipher
    encrypt = cipher.encrypt

    def fail_on_token(value: str) -> bytes:
        if value.startswith("fixture"):
            raise RuntimeError("simulated failure after account write")
        return encrypt(value)

    monkeypatch.setattr(cipher, "encrypt", fail_on_token)
    failed = await client.put(PATH, json=B)
    assert failed.status_code == 500
    assert "simulated" not in failed.text
    assert (await client.get(PATH)).json()["data"] == first.json()["data"]
    assert await app.state.sessions.get(uid, Provider.PORTAL) == original
    async with app.state.engine.connect() as conn:
        assert not await conn.scalar(
            text("SELECT 1 FROM user_deletion_logs WHERE subject_ref=:ref"), {"ref": str(uid)}
        )


@db
async def test_delete_requires_current_revision(api):
    _, client, _ = api
    first = (await client.put(PATH, json=A)).json()["data"]["updated_at"]
    current = (await client.put(PATH, json=B)).json()["data"]["updated_at"]
    assert (await client.delete(PATH)).status_code == 422
    assert (await client.delete(PATH, headers={"X-Account-Revision": first})).status_code == 409
    assert (await client.delete(PATH, headers={"X-Account-Revision": current})).status_code == 204
    assert (await client.delete(PATH, headers={"X-Account-Revision": current})).status_code == 409
