from collections.abc import Callable
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.modules.sessions import Account, Credentials, Provider, Session, SessionError


class Cipher:
    """Legacy Fernet strings are stored as their original UTF-8 bytes."""

    def __init__(self, key: str) -> None:
        self._cipher = Fernet(key)

    def encrypt(self, value: str) -> bytes:
        return self._cipher.encrypt(value.encode())

    def decrypt(self, value: bytes) -> str:
        try:
            return self._cipher.decrypt(value).decode()
        except (InvalidToken, UnicodeError):
            raise SessionError("UTH_DECRYPT_FAILED") from None


class PostgresSessions:
    def __init__(
        self, engine: AsyncEngine, cipher: Cipher, portal_expiry: Callable[[str], datetime]
    ) -> None:
        self.engine = engine
        self.cipher = cipher
        self.portal_expiry = portal_expiry

    async def load(self, user_id: int, provider: Provider) -> Account:
        async with self.engine.connect() as conn:
            result = await conn.execute(
                text("""
                SELECT u.external_id,a.updated_at,a.username_encrypted,a.password_encrypted,
                       s.session_encrypted,s.expires_at
                FROM school_accounts a JOIN users u ON u.id=a.user_id LEFT JOIN school_sessions s
                  ON s.user_id=a.user_id AND s.provider=:provider
                  AND s.updated_at >= a.updated_at
                WHERE a.user_id=:uid
            """),
                {"uid": user_id, "provider": provider.value},
            )
            row = result.mappings().one_or_none()
        if not row:
            raise SessionError("ACCOUNT_NOT_LINKED")
        portal = None
        expiry = row["expires_at"]
        if provider == Provider.PORTAL and expiry and expiry > datetime.now(UTC):
            try:
                token = self.cipher.decrypt(row["session_encrypted"])
                portal = Session(provider, token, min(expiry, self.portal_expiry(token)))
            except SessionError:
                # Corrupt cached sessions are replaceable. Credential failures below must propagate.
                portal = None
        return Account(
            row["updated_at"],
            Credentials(
                self.cipher.decrypt(row["username_encrypted"]),
                self.cipher.decrypt(row["password_encrypted"]),
                row["external_id"],
            ),
            portal,
        )

    async def accept(self, user_id: int, revision: datetime, session: Session) -> None:
        async with self.engine.begin() as conn:
            current = await conn.scalar(
                text("""
                SELECT updated_at FROM school_accounts WHERE user_id=:uid FOR UPDATE
            """),
                {"uid": user_id},
            )
            if current != revision:
                raise SessionError("ACCOUNT_CHANGED")
            if session.provider == Provider.PORTAL:
                await conn.execute(
                    text("""
                    INSERT INTO school_sessions
                      (user_id,provider,session_encrypted,issued_at,expires_at)
                    VALUES (:uid,'portal',:token,now(),:expiry)
                    ON CONFLICT (user_id,provider) DO UPDATE SET
                      session_encrypted=EXCLUDED.session_encrypted,issued_at=now(),
                      expires_at=EXCLUDED.expires_at,updated_at=now()
                """),
                    {
                        "uid": user_id,
                        "token": self.cipher.encrypt(session.token),
                        "expiry": session.expires_at,
                    },
                )

    async def revoke(self, user_id: int, provider: Provider) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM school_sessions WHERE user_id=:uid AND provider=:provider"),
                {"uid": user_id, "provider": provider.value},
            )
