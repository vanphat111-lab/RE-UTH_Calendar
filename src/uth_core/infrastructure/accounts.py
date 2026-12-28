from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.infrastructure.sessions import Cipher
from uth_core.modules.sessions import Credentials, Session, SessionError


async def _replace_user(conn: AsyncConnection, user_id: int, pause_calendar: bool = False) -> int:
    """Preserve the caller's spam state, never its old personal data."""
    params = {"uid": user_id}
    ext = await conn.scalar(
        text("SELECT external_id FROM calendar_subscriptions WHERE user_id=:uid FOR UPDATE"), params
    )
    if ext:
        if not pause_calendar:
            raise SessionError("CALENDAR_LINKED")
        # Preserve a previously confirmed full cleanup. A replacement alone only pauses.
        await conn.execute(
            text("""
            INSERT INTO caldera_cleanups(external_id,action) VALUES (:ext,'PAUSE')
            ON CONFLICT(external_id) DO NOTHING
        """),
            dict(ext=ext),
        )
    await conn.execute(
        text("""
        DELETE FROM notification_deliveries d USING users u
        WHERE u.id=:uid AND d.client_id=u.client_id AND d.recipient_id=u.external_id
    """),
        params,
    )
    await conn.execute(
        text("""
        INSERT INTO user_deletion_logs(subject_ref,reason)
        VALUES (CAST(CAST(:uid AS bigint) AS text),'ACCOUNT_REPLACED')
    """),
        params,
    )
    # DELETE cascades to the old account, sessions, settings, deadlines and jobs.
    previous = (
        (
            await conn.execute(
                text("""
        DELETE FROM users WHERE id=:uid
        RETURNING client_id,external_id,banned_until,ban_reason,spam_violations,
                  last_violation_at,spam_windows::text AS windows
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    result = await conn.execute(
        text("""
        INSERT INTO users(client_id,external_id,banned_until,ban_reason,spam_violations,
                          last_violation_at,spam_windows)
        VALUES (:client_id,:external_id,:banned_until,:ban_reason,:spam_violations,
                :last_violation_at,CAST(:windows AS jsonb))
        RETURNING id
    """),
        dict(previous),
    )
    return result.scalar_one()


class PostgresAccounts:
    def __init__(
        self, engine: AsyncEngine, cipher: Cipher | None, *, pause_calendar: bool = False
    ) -> None:
        self.engine = engine
        self.cipher = cipher
        self.pause_calendar = pause_calendar

    async def revision(self, user_id: int) -> datetime | None:
        async with self.engine.connect() as conn:
            result = await conn.execute(
                text("""
                SELECT a.updated_at FROM users u LEFT JOIN school_accounts a ON a.user_id=u.id
                WHERE u.id=:uid
            """),
                {"uid": user_id},
            )
            row = result.one_or_none()
            if row is None:
                raise SessionError("ACCOUNT_CHANGED")
            return row.updated_at

    async def save(
        self, user_id: int, expected: datetime | None, credentials: Credentials, session: Session
    ) -> datetime:
        if self.cipher is None:
            raise SessionError("UTH_NOT_CONFIGURED")
        async with self.engine.begin() as conn:
            params = {"uid": user_id}
            if not await conn.scalar(text("SELECT id FROM users WHERE id=:uid FOR UPDATE"), params):
                raise SessionError("ACCOUNT_CHANGED")
            result = await conn.execute(
                text("""
                SELECT username_encrypted,updated_at FROM school_accounts
                WHERE user_id=:uid FOR UPDATE
            """),
                params,
            )
            old = result.one_or_none()
            if (old.updated_at if old else None) != expected:
                raise SessionError("ACCOUNT_CHANGED")
            if (
                old
                and self.cipher.decrypt(old.username_encrypted).casefold()
                != credentials.username.casefold()
            ):
                user_id = await _replace_user(conn, user_id, self.pause_calendar)
                params = {"uid": user_id}
            if not session.valid():
                raise SessionError("INVALID_PORTAL_TOKEN")
            saved = await conn.execute(
                text("""
                INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted)
                VALUES (:uid,:name,:password)
                ON CONFLICT (user_id) DO UPDATE SET
                    username_encrypted=EXCLUDED.username_encrypted,
                    password_encrypted=EXCLUDED.password_encrypted,
                    updated_at=GREATEST(clock_timestamp(),school_accounts.updated_at+interval '1 microsecond')
                RETURNING updated_at
            """),
                {
                    **params,
                    "name": self.cipher.encrypt(credentials.username),
                    "password": self.cipher.encrypt(credentials.password),
                },
            )
            updated = saved.scalar_one()
            await conn.execute(text("DELETE FROM school_sessions WHERE user_id=:uid"), params)
            await conn.execute(
                text("""
                INSERT INTO school_sessions(user_id,provider,session_encrypted,issued_at,expires_at,updated_at)
                VALUES (:uid,'portal',:token,:updated,:expires,:updated)
            """),
                {
                    **params,
                    "token": self.cipher.encrypt(session.token),
                    "expires": session.expires_at,
                    "updated": updated,
                },
            )
            await conn.execute(
                text("INSERT INTO user_preferences(user_id) VALUES (:uid) ON CONFLICT DO NOTHING"),
                params,
            )
            await conn.execute(
                text("INSERT INTO user_retention(user_id) VALUES (:uid) ON CONFLICT DO NOTHING"),
                params,
            )
            return updated
