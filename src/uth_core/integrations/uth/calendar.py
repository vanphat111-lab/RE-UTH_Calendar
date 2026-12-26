"""Read UTH calendars. Keep upstream records intact for rendering and Caldera."""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta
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


class UthCalendar:
    def __init__(self, sessions: Sessions, transport: UthLogin) -> None:
        self.sessions = sessions
        self.transport = transport

    async def _read(
        self,
        user_id: int,
        provider: Provider,
        operation: str,
        fetch: Callable[[httpx.AsyncClient, Session], Awaitable[Rows]],
    ) -> Rows:
        session = await self.sessions.get(user_id, provider)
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

        return await self._read(user_id, Provider.PORTAL, f"schedule.{scope.name.lower()}", fetch)

    async def week(self, user_id: int, target: date) -> Rows:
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
        return rows

    async def months(self, user_id: int, provider: Provider, months: list[date]) -> Rows:
        if provider not in (Provider.COURSE, Provider.THNN) or not months:
            raise ValueError("Moodle provider and at least one month required")
        payload = moodle.monthly_payload(months)

        async def fetch(http: httpx.AsyncClient, session: Session) -> Rows:
            return await moodle.request_calendar(http, session, payload)

        return await self._read(user_id, provider, "calendar.months", fetch)

    async def deadlines(
        self, user_id: int, provider: Provider, start: datetime, days: int = 7
    ) -> Rows:
        months, first, last = moodle.prepare_window(start, days)
        data = await self.months(user_id, provider, months)
        return moodle.deadline_events(data, first, last)
