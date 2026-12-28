import asyncio
from dataclasses import replace
from datetime import datetime
from typing import Any, Protocol

from uth_core.application.accounts import Accounts
from uth_core.modules.deadlines import (
    CompletionStore,
    Failure,
    Key,
    Results,
    Source,
    SourceError,
    Success,
    deadline,
)
from uth_core.modules.sessions import Provider, SessionError


class MoodleCalendar(Protocol):
    async def deadlines(
        self, user_id: int, provider: Provider, start: datetime, days: int, *, revision: datetime
    ) -> list[dict[str, Any]]: ...


class Deadlines:
    def __init__(
        self,
        accounts: Accounts,
        calendar: MoodleCalendar | None,
        store: CompletionStore,
        origins: dict[Provider, str],
    ) -> None:
        self.accounts = accounts
        self.calendar = calendar
        self.store = store
        self.origins = origins

    async def _fetch(
        self, uid: int, source: Source, start: datetime, days: int, revision: datetime
    ) -> Success | Failure:
        if self.calendar is None:
            raise SessionError("UTH_NOT_CONFIGURED")
        provider = Provider(source)
        try:
            rows = await self.calendar.deadlines(uid, provider, start, days, revision=revision)
            items = {}
            for row in rows:
                item = deadline(row, self.origins[provider])
                items.setdefault(item.id, item)
            return Success(list(items.values()))
        except SessionError as exc:
            code = str(exc)
            if code in {
                "ACCOUNT_CHANGED",
                "ACCOUNT_NOT_LINKED",
                "UTH_DECRYPT_FAILED",
            }:
                raise
            reason = {
                "UTH_TIMEOUT": "TIMEOUT",
                "UTH_RATE_LIMITED": "RATE_LIMITED",
                "INVALID_CREDENTIALS": "INVALID_CREDENTIALS",
                "UTH_ACCESS_DENIED": "ACCESS_DENIED",
                "VERIFICATION_REQUIRED": "VERIFICATION_REQUIRED",
                "SESSION_REJECTED": "SESSION_REJECTED",
                "SESSION_REVOKED": "SESSION_REVOKED",
                "INVALID_MOODLE_FORM": "INVALID_DATA",
                "INVALID_MOODLE_SESSION": "INVALID_DATA",
                "UTH_INVALID_JSON": "INVALID_DATA",
                "UTH_INVALID_DATA": "INVALID_DATA",
                "INVALID_MOODLE_EVENT": "INVALID_DATA",
                "INVALID_MOODLE_RESPONSE": "INVALID_DATA",
                "INCOMPLETE_MOODLE_RESPONSE": "INVALID_DATA",
            }.get(code, "UNAVAILABLE")
            return Failure(SourceError(f"{source.upper()}_{reason}"))

    async def read(self, uid: int, start: datetime, days: int) -> Results:
        revision = await self.accounts.status(uid)
        if revision is None:
            raise SessionError("ACCOUNT_NOT_LINKED")
        course, thnn = await asyncio.gather(
            self._fetch(uid, "course", start, days, revision),
            self._fetch(uid, "thnn", start, days, revision),
        )
        await self._observe(uid, revision, [("course", course), ("thnn", thnn)])
        return Results(course, thnn)

    async def read_source(
        self, uid: int, source: Source, start: datetime, days: int
    ) -> Success | Failure:
        revision = await self.accounts.status(uid)
        if revision is None:
            raise SessionError("ACCOUNT_NOT_LINKED")
        result = await self._fetch(uid, source, start, days, revision)
        await self._observe(uid, revision, [(source, result)])
        return result

    async def _observe(
        self, uid: int, revision: datetime, pairs: list[tuple[Source, Success | Failure]]
    ) -> None:
        due: dict[Key, datetime] = {}
        for source, result in pairs:
            if isinstance(result, Success):
                for item in result.items:
                    due[source, item.id] = item.due_at
        marked = await self.store.observe(uid, revision, due)
        for source, result in pairs:
            if isinstance(result, Success):
                result.items[:] = [
                    replace(item, completed=True) if (source, item.id) in marked else item
                    for item in result.items
                ]

    async def mark(self, uid: int, key: Key, completed: bool) -> None:
        await self.store.mark(uid, key, completed)

    async def cleanup(self, now: datetime) -> int:
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware cleanup time required")
        return await self.store.cleanup(now)
