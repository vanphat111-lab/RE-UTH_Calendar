"""Read UTH calendars. Keep upstream records intact for rendering and Caldera."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

import httpx
import structlog

from uth_core.integrations.uth import moodle
from uth_core.integrations.uth.portal import Throttled
from uth_core.integrations.uth.responses import Record, RejectedSession, Rows, read_json, rows_from
from uth_core.integrations.uth.transport import UthLogin
from uth_core.modules.sessions import Provider, Session, SessionError, Sessions


class Scope(StrEnum):
    DAY = "ngay"
    WEEK = "tuan"
    MONTH = "thang"


def _key(row: Record) -> tuple[str, int, int] | None:
    code, start, end = row.get("maLopHocPhan"), row.get("tuTiet"), row.get("denTiet")
    if isinstance(code, str) and code and type(start) is int and type(end) is int:
        return code, start, end
    return None


def _start(row: Record) -> str | None:
    try:
        return time.fromisoformat(row["tuGio"]).strftime("%H:%M")
    except (KeyError, TypeError, ValueError):
        return None


type MonthKey = tuple[int, datetime, Provider, tuple[date, ...]]


class UthCalendar:
    def __init__(self, sessions: Sessions, transport: UthLogin) -> None:
        self.observe: Callable[..., Awaitable[None]] | None = None
        self._closing = False
        self.sessions = sessions
        self.transport = transport
        self._pending: dict[MonthKey, tuple[datetime, asyncio.Task[Rows]]] = {}

    async def _observe(
        self, uid: int, scope: str, periods: list[date], rows: Rows, stamp: datetime
    ) -> None:
        if not self.observe:
            return
        try:
            async with asyncio.timeout(2):
                await self.observe(uid, scope, periods, rows, stamp)
        except Exception as exc:
            # A sync failure must never turn a successful school read into an error.
            structlog.get_logger().warning("calendar.observe_failed", error_type=type(exc).__name__)

    def evict_user(self, uid: int) -> None:
        for key, (_, task) in list(self._pending.items()):
            if key[0] == uid:
                del self._pending[key]
                task.cancel("account removed")

    async def close(self) -> None:
        self._closing = True
        tasks = [task for _, task in self._pending.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._pending.clear()

    def _finish(self, key: MonthKey, task: asyncio.Task[Rows]) -> None:
        if key in self._pending and self._pending[key][1] is task:
            del self._pending[key]
        if not task.cancelled():
            task.exception()

    async def _read(
        self,
        user_id: int,
        provider: Provider,
        operation: str,
        fetch: Callable[[httpx.AsyncClient, Session], Awaitable[Rows]],
        *,
        revision: datetime | None = None,
    ) -> Rows:
        session = await self.sessions.get(user_id, provider, revision=revision)
        for attempt in range(2):
            try:
                async with self.transport.connection(provider, operation=operation) as http:
                    if attempt:
                        structlog.get_logger().info(
                            "uth.request.retry", provider=provider.value, operation=operation
                        )
                    return await fetch(http, session)
            except RejectedSession:
                if attempt:
                    await self.sessions.revoke(user_id, provider, rejected=session)
                    raise
                session = await self.sessions.refresh(user_id, session)
        raise AssertionError("unreachable")

    async def schedule(self, user_id: int, target: date, scope: Scope = Scope.DAY) -> Rows:
        if scope == Scope.WEEK:
            target -= timedelta(days=target.weekday())
        elif scope == Scope.MONTH:
            target = target.replace(day=1)

        async def fetch(http: httpx.AsyncClient, session: Session) -> Rows:
            response = await http.get(
                f"/api/v1/lichhoc/{scope.value}",
                params={"date": target.isoformat()},
                headers={"Accept": "application/json", "Authorization": f"Bearer {session.token}"},
            )
            data = read_json(response)
            if isinstance(data, dict) and data.get("status") == 429:
                raise Throttled(response.headers.get("Retry-After"))
            if (
                not isinstance(data, dict)
                or data.get("success") is not True
                or data.get("status") not in (None, 200)
            ):
                raise SessionError("INVALID_PORTAL_RESPONSE")
            return rows_from(data.get("body"))

        stamp = datetime.now(UTC)
        rows = await self._read(user_id, Provider.PORTAL, f"schedule.{scope.name.lower()}", fetch)
        await self._observe(user_id, "portal_" + scope.name.lower(), [target], rows, stamp)
        return rows

    async def week(self, user_id: int, target: date) -> Rows:
        stamp = datetime.now(UTC)
        rows = await self.schedule(user_id, target, Scope.WEEK)
        missing: dict[date, Rows] = defaultdict(list)
        monday = target - timedelta(days=target.weekday())
        for row in rows:
            if not _start(row) and _key(row):
                try:
                    day = datetime.strptime(row["ngayBatDauHoc"], "%d/%m/%Y").date()
                except (ValueError, TypeError, KeyError):
                    continue
                if 0 <= (day - monday).days < 7:
                    missing[day].append(row)
        for day, items in sorted(missing.items()):
            try:
                daily = await self.schedule(user_id, day)
            except SessionError as exc:
                if str(exc) in {"ACCOUNT_CHANGED", "SESSION_REVOKED", "ACCOUNT_NOT_LINKED"}:
                    raise
                break
            for row in items:
                starts = {
                    _start(other) for other in daily if _key(other) == _key(row) and _start(other)
                }
                if len(starts) == 1:
                    row["tuGio"] = starts.pop()
        if missing:
            await self._observe(user_id, "portal_week", [monday], rows, stamp)
        return rows

    async def months(
        self,
        user_id: int,
        provider: Provider,
        months: list[date],
        *,
        revision: datetime | None = None,
    ) -> Rows:
        if provider not in (Provider.COURSE, Provider.THNN) or not months:
            raise ValueError("Moodle provider and at least one month required")
        payload = moodle.monthly_payload(months)

        async def fetch(http: httpx.AsyncClient, session: Session) -> Rows:
            return await moodle.request_calendar(http, session, payload)

        stamp = datetime.now(UTC)
        rows = await self._read(user_id, provider, "calendar.months", fetch, revision=revision)
        await self._observe(user_id, provider.value, months, rows, stamp)
        return rows

    async def deadlines(
        self,
        user_id: int,
        provider: Provider,
        start: datetime,
        days: int = 7,
        *,
        revision: datetime | None = None,
    ) -> Rows:
        stamp = datetime.now(UTC)
        months, first, last = moodle.prepare_window(start, days)
        if revision is None:
            data = await self.months(user_id, provider, months)
        else:
            # The upstream payload is monthly. Each caller filters its own exact window.
            key = (user_id, revision, provider, tuple(months))
            pending = self._pending.get(key)
            if pending is None or pending[1].done():
                task = asyncio.create_task(
                    self.months(user_id, provider, months, revision=revision)
                )
                self._pending[key] = stamp, task
                task.add_done_callback(lambda done: self._finish(key, done))
            else:
                # Joined reads must not make an older response look newer.
                stamp, task = pending
                structlog.get_logger().info(
                    "uth.request.join", provider=provider.value, operation="calendar.months"
                )
            try:
                data = await asyncio.shield(task)
            except asyncio.CancelledError:
                caller = asyncio.current_task()
                if task.cancelled() and caller and not caller.cancelling() and not self._closing:
                    raise SessionError("ACCOUNT_CHANGED") from None
                raise
        events = moodle.deadline_events(data, first, last)
        if events:
            await self._observe(user_id, provider.value, [], events, stamp)
        return events
