"""Normalize Portal records without exposing the upstream payload."""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any
from urllib.parse import urlsplit

from uth_core.modules.sessions import SessionError


@dataclass(frozen=True)
class Weather:
    temperature: float
    description: str
    icon: str


@dataclass(frozen=True)
class Lesson:
    subject: str
    campus: str | None
    room: str | None
    start_time: str | None
    end_time: str | None
    start_period: int | None
    end_period: int | None
    suspended: bool
    course_url: str | None
    weather: Weather | None = None


@dataclass(frozen=True)
class Day:
    date: date
    classes: list[Lesson]


@dataclass(frozen=True)
class Week:
    start_date: date
    end_date: date
    days: list[Day]


def _clock(value: object) -> str | None:
    if isinstance(value, str):
        try:
            return time.fromisoformat(value).strftime("%H:%M")
        except ValueError:
            pass
    return None


def _text(value: object) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _link(value: object) -> str | None:
    if isinstance(value, str):
        try:
            parts = urlsplit(value)
            if parts.scheme in ("https", "http") and parts.hostname and not parts.username:
                return value
        except ValueError:
            pass
    return None


def lesson_date(row: dict[str, Any]) -> date:
    try:
        return datetime.strptime(row["ngayBatDauHoc"], "%d/%m/%Y").date()
    except (ValueError, TypeError, KeyError):
        raise SessionError("INVALID_SCHEDULE_DATE") from None


def lesson(row: dict[str, Any]) -> Lesson:
    room = _text(row.get("tenPhong"))
    location = f"{room or ''} {row.get('coSoToDisplay') or ''}".casefold()
    campus = next(
        (f"CS{i}" for i in (1, 2, 3) if f"cs{i}" in location or f"cơ sở {i}" in location), None
    )
    start, end = row.get("tuTiet"), row.get("denTiet")
    if type(start) is not int or type(end) is not int or not 0 < start <= end:
        start = end = None
    return Lesson(
        subject=_text(row.get("tenMonHoc")) or "Môn học",
        campus=campus,
        room=room,
        start_time=_clock(row.get("tuGio")),
        end_time=_clock(row.get("denGio")),
        start_period=start,
        end_period=end,
        suspended=row.get("isTamNgung") in (True, 1, "1", "true"),
        course_url=_link(row.get("link")),
    )
