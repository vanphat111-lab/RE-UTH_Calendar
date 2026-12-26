"""Session contracts for linked accounts. User IDs are internal users.id values."""

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from time import monotonic
from typing import Protocol

import structlog

log = structlog.get_logger()


class Provider(StrEnum):
    PORTAL = "portal"
    COURSE = "course"
    THNN = "thnn"


class SessionError(Exception):
    """Safe error code only, never the provider's raw response."""


class RateLimited(SessionError):
    def __init__(self, seconds: int) -> None:
        super().__init__("UTH_RATE_LIMITED")
        self.retry_after = seconds


@dataclass(frozen=True, repr=False)
class Credentials:
    username: str
    password: str
    external_id: str | None = None


@dataclass(frozen=True)
class Session:
    provider: Provider
    token: str = field(repr=False)
    expires_at: datetime
    cookies: tuple[tuple[str, str], ...] = field(default=(), repr=False)

    def valid(self) -> bool:
        return self.expires_at > datetime.now(UTC)


@dataclass(frozen=True)
class Account:
    revision: datetime
    credentials: Credentials
    portal: Session | None = None


class SessionStore(Protocol):
    async def load(self, user_id: int, provider: Provider) -> Account: ...
    async def accept(self, user_id: int, revision: datetime, session: Session) -> None: ...
    async def revoke(self, user_id: int, provider: Provider) -> None: ...


class Login(Protocol):
    async def login(
        self, user_id: int, provider: Provider, credentials: Credentials
    ) -> Session: ...


type Key = tuple[int, Provider]


class Sessions:
    """Single-process cache. A revoked or replaced account cannot revive a pending login."""

    def __init__(self, store: SessionStore, client: Login, capacity: int = 1024) -> None:
        self.store = store
        self.client = client
        self.capacity = capacity
        self._cache: OrderedDict[Key, tuple[datetime, Session]] = OrderedDict()
        self._pending: dict[Key, asyncio.Task[Session]] = {}
        self._locks = [asyncio.Lock() for _ in range(128)]
        self._running: set[asyncio.Task[Session]] = set()
        self._blocked: OrderedDict[Key, tuple[datetime, str, float]] = OrderedDict()
        self._closed = False

    def _lock(self, key: Key) -> asyncio.Lock:
        return self._locks[hash(key) % len(self._locks)]

    async def get(
        self, user_id: int, provider: Provider, *, revision: datetime | None = None
    ) -> Session:
        key = (user_id, provider)
        if self._closed:
            raise SessionError("SESSIONS_CLOSED")
        task = self._pending.get(key)
        if task is None:
            # Only Moodle sessions live entirely in RAM. The caller has just read
            # this revision and must check it again before returning the results.
            if revision is not None and provider != Provider.PORTAL:
                cached = self._cache.get(key)
                if cached and cached[0] == revision and cached[1].valid():
                    self._cache.move_to_end(key)
                    log.info("uth.session.hit", provider=provider.value, source="memory")
                    return cached[1]
            if len(self._running) >= self.capacity:
                raise SessionError("UTH_BUSY")
            task = asyncio.create_task(self._resolve(key))
            self._pending[key] = task
            self._running.add(task)
            task.add_done_callback(lambda done: self._finish(key, done))
        else:
            log.info("uth.session.join", provider=provider.value)
        return await asyncio.shield(task)

    def _finish(self, key: Key, done: asyncio.Task[Session]) -> None:
        self._running.discard(done)
        if self._pending.get(key) is done:
            del self._pending[key]
        if not done.cancelled():
            done.exception()

    async def _resolve(self, key: Key) -> Session:
        user_id, provider = key
        async with self._lock(key):
            if self._pending.get(key) is not asyncio.current_task():
                raise SessionError("SESSION_REVOKED")
            try:
                account = await self.store.load(user_id, provider)
            except SessionError:
                self._cache.pop(key, None)
                raise
            cached = self._cache.get(key)
            if (
                cached
                and cached[0] == account.revision
                and cached[1].valid()
                and (provider != Provider.PORTAL or account.portal == cached[1])
            ):
                self._cache.move_to_end(key)
                log.info("uth.session.hit", provider=provider.value, source="memory")
                return cached[1]
            self._cache.pop(key, None)
            if account.portal is not None and account.portal.valid():
                self._remember(key, account.revision, account.portal)
                log.info("uth.session.hit", provider=provider.value, source="database")
                return account.portal
            log.info("uth.session.miss", provider=provider.value)
            blocked = self._blocked.get(key)
            if blocked and blocked[0] == account.revision and blocked[2] > monotonic():
                raise SessionError(blocked[1])
            self._blocked.pop(key, None)
        try:
            session = await self.client.login(user_id, provider, account.credentials)
        except SessionError as exc:
            code = str(exc)
            if (
                provider == Provider.PORTAL
                and self._pending.get(key) is asyncio.current_task()
                and code in {"INVALID_CREDENTIALS", "OTP_REQUIRED", "VERIFICATION_REQUIRED"}
            ):
                until = monotonic() + 300 if code == "VERIFICATION_REQUIRED" else float("inf")
                self._blocked[key] = (account.revision, code, until)
                if len(self._blocked) > self.capacity:
                    self._blocked.popitem(last=False)
            raise
        async with self._lock(key):
            if self._pending.get(key) is not asyncio.current_task():
                raise SessionError("SESSION_REVOKED")
            if session.provider != provider or not session.valid():
                raise SessionError("INVALID_SESSION")
            await self.store.accept(user_id, account.revision, session)
            self._remember(key, account.revision, session)
            return session

    def _remember(self, key: Key, revision: datetime, session: Session) -> None:
        self._cache[key] = (revision, session)
        if len(self._cache) > self.capacity:
            self._cache.popitem(last=False)

    async def refresh(self, user_id: int, rejected: Session) -> Session:
        log.info("uth.session.refresh", provider=rejected.provider.value)
        await self.revoke(user_id, rejected.provider, rejected=rejected)
        return await self.get(user_id, rejected.provider)

    async def revoke(
        self, user_id: int, provider: Provider, *, rejected: Session | None = None
    ) -> None:
        """A late 401 for an old token must not discard its replacement."""
        key = (user_id, provider)
        async with self._lock(key):
            current = self._cache.get(key)
            if rejected is not None:
                if rejected.provider != provider:
                    raise SessionError("INVALID_SESSION")
                if current:
                    if current[1] != rejected:
                        return
                elif provider == Provider.PORTAL and key not in self._pending:
                    # The LRU may have evicted a token that is still persisted.
                    if (await self.store.load(user_id, provider)).portal != rejected:
                        return
                else:
                    return
            self._blocked.pop(key, None)
            self._pending.pop(key, None)
            self._cache.pop(key, None)
            await self.store.revoke(user_id, provider)
            log.info("uth.session.revoked", provider=provider.value)

    async def evict_user(self, user_id: int) -> None:
        """Discard stale in-memory work without deleting the newly verified DB session."""
        for provider in Provider:
            key = (user_id, provider)
            async with self._lock(key):
                self._blocked.pop(key, None)
                self._pending.pop(key, None)
                self._cache.pop(key, None)

    async def clear_user(self, user_id: int) -> None:
        for provider in Provider:
            await self.revoke(user_id, provider)

    async def close(self) -> None:
        self._closed = True
        tasks = list(self._running)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._cache.clear()
        self._blocked.clear()
