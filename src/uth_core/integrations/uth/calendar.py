"""Read UTH calendars. Keep upstream records intact for rendering and Caldera."""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any

import httpx
import structlog

from uth_core.integrations.uth.portal import Throttled
from uth_core.integrations.uth.transport import RejectedSession, UthLogin
from uth_core.modules.sessions import Provider, Session, SessionError, Sessions

type Record = dict[str, Any]
type Rows = list[Record]


class Scope(StrEnum):
    DAY = "ngay"
    WEEK = "tuan"
    MONTH = "thang"


def _json(response: httpx.Response) -> Any:
    if response.status_code != 200:
        raise SessionError("UTH_HTTP_ERROR")
    try:
        return response.json()
    except ValueError:
        raise SessionError("UTH_INVALID_JSON") from None


def _rows(value: Any) -> Rows:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise SessionError("UTH_INVALID_DATA")
    return value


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


def monthly_payload(months: list[date]) -> Rows:
    return [
        {
            "index": idx,
            "methodname": "core_calendar_get_calendar_monthly_view",
            "args": {
                "year": str(month.year),
                "month": str(month.month),
                "courseid": 1,
                "day": 1,
                "view": "month",
            },
        }
        for idx, month in enumerate(months)
    ]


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
            data = _json(response)
            if isinstance(data, dict) and data.get("status") == 429:
                raise Throttled(response.headers.get("Retry-After"))
            if (
                not isinstance(data, dict)
                or data.get("success") is not True
                or data.get("status") not in (None, 200)
            ):
                raise SessionError("INVALID_PORTAL_RESPONSE")
            return _rows(data.get("body"))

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
        payload = monthly_payload(months)

        async def fetch(http: httpx.AsyncClient, session: Session) -> Rows:
            http.cookies.update(dict(session.cookies))
            response = await http.post(
                "/lib/ajax/service.php",
                params={"sesskey": session.token},
                headers={"Connection": "close", "Accept": "application/json, text/plain, */*"},
                json=payload,
            )
            if response.url.path == "/login/index.php":
                raise RejectedSession("SESSION_REJECTED")
            rows = _rows(_json(response))
            for item in rows:
                error = item.get("exception")
                if (
                    item.get("error")
                    and isinstance(error, dict)
                    and error.get("errorcode")
                    in ("invalidsesskey", "requireloginerror", "notloggedin")
                ):
                    raise RejectedSession("SESSION_REJECTED")
            if len(rows) != len(payload):
                raise SessionError("INCOMPLETE_MOODLE_RESPONSE")
            return rows

        return await self._read(user_id, provider, "calendar.months", fetch)

    async def deadlines(
        self, user_id: int, provider: Provider, start: datetime, days: int = 7
    ) -> Rows:
        if start.utcoffset() is None or days <= 0:
            raise ValueError("Timezone-aware start and positive days required")
        end = start + timedelta(days=days)
        month = start.date().replace(day=1)
        months = []
        while month <= end.date():
            months.append(month)
            if (month.year, month.month) == (end.year, end.month):
                break
            month = (month + timedelta(days=32)).replace(day=1)
        data = await self.months(user_id, provider, months)
        events: dict[int | str, Record] = {}
        for item in data:
            if item.get("error") or not isinstance(item.get("data"), dict):
                raise SessionError("INVALID_MOODLE_RESPONSE")
            for week in _rows(item["data"].get("weeks")):
                for day in _rows(week.get("days")):
                    for event in _rows(day.get("events")):
                        stamp = event.get("timesort")
                        ident = event.get("id")
                        if (
                            type(stamp) is not int
                            or not isinstance(ident, (str, int))
                            or isinstance(ident, bool)
                        ):
                            raise SessionError("INVALID_MOODLE_EVENT")
                        if int(start.timestamp()) <= stamp <= int(end.timestamp()):
                            events.setdefault(ident, event)
        return sorted(events.values(), key=lambda event: event["timesort"])
