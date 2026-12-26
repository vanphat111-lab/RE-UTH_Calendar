"""Link one verified school account to an internal user."""

from datetime import datetime
from typing import Protocol

from uth_core.modules.sessions import Credentials, Login, Provider, Session, SessionError, Sessions


class AccountStore(Protocol):
    async def revision(self, user_id: int) -> datetime | None: ...

    async def save(
        self, user_id: int, expected: datetime | None, credentials: Credentials, session: Session
    ) -> datetime: ...


class Accounts:
    def __init__(self, store: AccountStore, login: Login, sessions: Sessions | None) -> None:
        self.store = store
        self.login = login
        self.sessions = sessions

    async def status(self, user_id: int) -> datetime | None:
        return await self.store.revision(user_id)

    async def link(self, user_id: int, credentials: Credentials) -> datetime:
        if self.sessions is None:
            raise SessionError("UTH_NOT_CONFIGURED")
        previous = await self.store.revision(user_id)
        # No database locks or open transaction during the external request.
        verified = await self.login.login(user_id, Provider.PORTAL, credentials)
        if verified.provider != Provider.PORTAL or not verified.token or not verified.valid():
            raise SessionError("INVALID_PORTAL_TOKEN")
        updated = await self.store.save(user_id, previous, credentials, verified)
        await self.sessions.evict_user(user_id)
        return updated
