from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit
from zoneinfo import ZoneInfo

from uth_core.modules.sessions import SessionError

SCHOOL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
type Source = Literal["course", "thnn"]
type Key = tuple[Source, str]


@dataclass(frozen=True)
class Deadline:
    id: str
    title: str
    course_name: str | None
    due_at: datetime
    url: str | None
    completed: bool = False


@dataclass(frozen=True)
class Success:
    items: list[Deadline]
    status: Literal["SUCCESS"] = "SUCCESS"


@dataclass(frozen=True)
class SourceError:
    code: str


@dataclass(frozen=True)
class Failure:
    error: SourceError
    status: Literal["ERROR"] = "ERROR"


@dataclass(frozen=True)
class Results:
    course: Success | Failure
    thnn: Success | Failure


class CompletionStore(Protocol):
    async def observe(self, uid: int, revision: datetime, due: dict[Key, datetime]) -> set[Key]: ...
    async def mark(self, uid: int, key: Key, completed: bool, due: datetime | None) -> None: ...
    async def cleanup(self, now: datetime) -> int: ...


def _text(value: object) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _url(value: object, origin: str) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme + "://" + parts.netloc != origin or not parts.path.startswith("/"):
            return None
        # Keep Moodle navigation IDs, never forward sesskey or login parameters.
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parts.query)
                if k in ("id", "cmid", "course") and v.isdecimal()
            ]
        )
        return parts._replace(query=query, fragment="").geturl()
    except ValueError:
        return None


def deadline(row: dict[str, object], origin: str) -> Deadline:
    ident, stamp = row.get("id"), row.get("timesort")
    if type(ident) not in (str, int) or type(stamp) is not int:
        raise SessionError("INVALID_MOODLE_EVENT")
    key = str(ident)
    if not key or any(c.isspace() for c in key) or len(key) > 256 or "/" in key or "\x00" in key:
        raise SessionError("INVALID_MOODLE_EVENT")
    try:
        due = datetime.fromtimestamp(stamp, SCHOOL_TZ)
    except (ValueError, OSError, OverflowError):
        raise SessionError("INVALID_MOODLE_EVENT") from None
    course = row.get("course")
    return Deadline(
        key,
        _text(row.get("name")) or _text(row.get("activityname")) or "Sự kiện Moodle",
        _text(course.get("fullname")) if isinstance(course, dict) else None,
        due,
        _url(row.get("url"), origin),
    )
