import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.infrastructure.sessions import Cipher, PostgresSessions
from uth_core.integrations.uth.portal import token_expiry
from uth_core.modules.sessions import (
    Account,
    Credentials,
    Provider,
    Session,
    SessionError,
    Sessions,
)


class Store:
    def __init__(self) -> None:
        self.revision = datetime.now(UTC)
        self.saved: list[Session] = []

    async def load(self, user_id: int, provider: Provider) -> Account:
        return Account(self.revision, Credentials("same", "example"))

    async def accept(self, user_id: int, revision: datetime, session: Session) -> None:
        self.saved.append(session)

    async def revoke(self, user_id: int, provider: Provider) -> None:
        pass


class Login:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.count = 0

    async def login(self, user_id: int, provider: Provider, credentials: Credentials) -> Session:
        self.count += 1
        token = f"fixture-{user_id}-{provider}-{self.count}"
        if provider == Provider.PORTAL:
            token += ".eyJleHAiOjQxMDI0NDQ4MDB9.example"
        self.started.set()
        await self.release.wait()
        return Session(provider, token, datetime.now(UTC) + timedelta(hours=1))


def test_legacy_fernet() -> None:
    key = Fernet.generate_key()
    cipher = Cipher(key.decode())
    old = Fernet(key).encrypt("mật khẩu".encode()).decode()
    assert cipher.decrypt(old.encode()) == "mật khẩu"
    assert Fernet(key).decrypt(cipher.encrypt("example")) == b"example"
    with pytest.raises(SessionError, match="UTH_DECRYPT_FAILED"):
        Cipher(Fernet.generate_key().decode()).decrypt(old.encode())


@pytest.mark.asyncio
async def test_single_refresh_and_isolation() -> None:
    store = Store()
    login = Login()
    sessions = Sessions(store, login)
    first = await sessions.get(1, Provider.COURSE)
    refreshed = await asyncio.gather(*(sessions.refresh(1, first) for _ in range(15)))
    assert len(set(refreshed)) == 1 and refreshed[0] != first and login.count == 2
    assert await sessions.refresh(1, first) == refreshed[0]
    assert await sessions.get(2, Provider.COURSE) != refreshed[0]
    assert await sessions.get(1, Provider.THNN) != refreshed[0]
    assert login.count == 4
    store.revision = datetime.now(UTC) + timedelta(seconds=2)
    assert await sessions.get(1, Provider.COURSE) != refreshed[0]
    await sessions.clear_user(1)
    await sessions.close()
    with pytest.raises(SessionError, match="SESSIONS_CLOSED"):
        await sessions.get(1, Provider.COURSE)


@pytest.mark.asyncio
async def test_revoke_during_login() -> None:
    store = Store()
    login = Login()
    login.release.clear()
    sessions = Sessions(store, login)
    pending = asyncio.create_task(sessions.get(1, Provider.PORTAL))
    await login.started.wait()
    await sessions.revoke(1, Provider.PORTAL)
    login.release.set()
    with pytest.raises(SessionError, match="SESSION_REVOKED"):
        await pending
    assert not store.saved


@pytest.mark.asyncio
async def test_cancelled_waiter_does_not_cancel_shared_login() -> None:
    login = Login()
    login.release.clear()
    sessions = Sessions(Store(), login)
    pending = asyncio.create_task(sessions.get(1, Provider.COURSE))
    await login.started.wait()
    pending.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending
    login.release.set()
    assert (await sessions.get(1, Provider.COURSE)).valid()
    assert login.count == 1


@pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
@pytest.mark.asyncio
async def test_restart_and_account_race(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEY", key)
    cipher = Cipher(key)
    app = create_app()
    async with LifespanManager(app):
        engine = app.state.engine
        async with engine.begin() as conn:
            uid = await conn.scalar(
                text(
                    "INSERT INTO users(client_id,external_id) VALUES ('test',:subject) RETURNING id"
                ),
                {"subject": uuid4().hex},
            )
            await conn.execute(
                text(
                    "INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted) VALUES (:uid,:name,:password)"
                ),
                {
                    "uid": uid,
                    "name": cipher.encrypt("example"),
                    "password": cipher.encrypt("private"),
                },
            )
        sessions = Sessions(PostgresSessions(engine, cipher, token_expiry), Login())
        original = await sessions.get(uid, Provider.PORTAL)
        await sessions.get(uid, Provider.THNN)
        await sessions.get(uid, Provider.COURSE)
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT provider,session_encrypted FROM school_sessions WHERE user_id=:uid"
                    ),
                    {"uid": uid},
                )
            ).all()
        assert len(rows) == 1 and rows[0].provider == "portal"
        assert original.token.encode() not in rows[0].session_encrypted
        assert cipher.decrypt(rows[0].session_encrypted) == original.token
        await sessions.close()
    app = create_app()
    async with LifespanManager(app):
        restored: Sessions = app.state.sessions
        login = Login()
        restored.client = login
        assert await restored.get(uid, Provider.PORTAL) == original and login.count == 0
        restored.capacity = 1
        await restored.get(uid, Provider.THNN)
        replacement = await restored.refresh(uid, original)
        assert replacement != original and login.count == 2
        await restored.get(uid, Provider.COURSE)
        assert await restored.refresh(uid, original) == replacement
        assert login.count == 3
        engine = app.state.engine
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE school_sessions SET session_encrypted=:token WHERE user_id=:uid"),
                {"uid": uid, "token": cipher.encrypt("old.eyJleHAiOjF9.example")},
            )
        await restored.get(uid, Provider.PORTAL)
        assert login.count == 4
        await restored.revoke(uid, Provider.PORTAL)
        login.started.clear()
        login.release.clear()
        pending = asyncio.create_task(restored.get(uid, Provider.PORTAL))
        await login.started.wait()
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE school_accounts SET updated_at=clock_timestamp() WHERE user_id=:uid"),
                {"uid": uid},
            )
        login.release.set()
        with pytest.raises(SessionError, match="ACCOUNT_CHANGED"):
            await pending
        async with engine.begin() as conn:
            assert not await conn.scalar(
                text("SELECT EXISTS(SELECT FROM school_sessions WHERE user_id=:uid)"), {"uid": uid}
            )
            await conn.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})
        with pytest.raises(SessionError, match="ACCOUNT_NOT_LINKED"):
            await restored.get(uid, Provider.PORTAL)


@pytest.mark.asyncio
async def test_moodle_hit_uses_existing_revision_without_credentials() -> None:
    class Counted(Store):
        loads = 0

        async def load(self, user_id: int, provider: Provider) -> Account:
            self.loads += 1
            return await super().load(user_id, provider)

    store = Counted()
    login = Login()
    sessions = Sessions(store, login)
    first = await sessions.get(1, Provider.COURSE, revision=store.revision)
    assert await sessions.get(1, Provider.COURSE, revision=store.revision) == first
    assert store.loads == login.count == 1
    store.revision += timedelta(seconds=1)
    assert await sessions.get(1, Provider.COURSE, revision=store.revision) != first
    assert store.loads == login.count == 2
    await sessions.close()
