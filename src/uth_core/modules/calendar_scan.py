"""Adapted from UTH_Calendar/source/ics at 989aeae."""

from datetime import date, datetime, time, timedelta
from uuid import UUID

from uth_core.modules.calendar_events import PORTAL_TZ

SOURCE_WINDOWS = {
    "portal": ((time(21), time(23)),),
    "course": ((time(23), time.max), (time(0), time(0, 45)), (time(13, 30), time(16))),
    "thnn": ((time(23), time.max), (time(0), time(0, 45)), (time(13, 30), time(16))),
}
MAINTENANCE = (time(1), time(4))
LOOKAHEAD = 30
NEAR_DEADLINES = 14
FULL_DEADLINES = 90
LEASE_MINUTES = 4
MAX_JOBS_PER_TICK = 4


def months_in_range(start, until):
    """Month starts intersecting [start, until)."""
    month = start.replace(day=1)
    while month < until:
        yield month
        month = (month + timedelta(days=32)).replace(day=1)


def month_days(rows, month):
    days = set()
    for row in rows:
        raw, count = row.get("date"), row.get("total")
        if not isinstance(raw, str) or type(count) is not int or count < 0:
            raise ValueError("invalid Portal month schedule")
        day = datetime.strptime(raw, "%d/%m/%Y").date()
        if day.replace(day=1) != month:
            raise ValueError("unexpected day in Portal month schedule")
        if count:
            days.add(day)
    return days


def _in_window(clock, windows):
    return any(start <= clock < end for start, end in windows)


def allowed_sources(now):
    clock = now.astimezone(PORTAL_TZ).time()
    if _in_window(clock, (MAINTENANCE,)):
        return [], False
    return [
        source for source, windows in SOURCE_WINDOWS.items() if _in_window(clock, windows)
    ], True


def _fresh(row, now, lifetime, requested_at):
    minimum = now - lifetime
    if requested_at:
        minimum = max(minimum, requested_at - timedelta(minutes=15))
    return bool(row and row["observed_at"] >= minimum)


def portal_plan(now, coverage, requested_at):
    today = now.astimezone(PORTAL_TZ).date()
    start = today + timedelta(days=1)
    until = start + timedelta(days=LOOKAHEAD)
    for month in months_in_range(start, until):
        row = coverage.get(("portal_month", month))
        if not _fresh(row, now, timedelta(hours=20), requested_at):
            return "month", month
        for value in row["details"]["days"]:
            day = date.fromisoformat(value)
            if start <= day < until:
                lifetime = timedelta(hours=20 if day < start + timedelta(days=7) else 144)
                if not _fresh(coverage.get(("portal_day", day)), now, lifetime, requested_at):
                    return "day", day
    return None


def deadline_plan(now, source, external_id, coverage, requested_at):
    local = now.astimezone(PORTAL_TZ)
    today = local.date()
    cohort_day = (local - timedelta(minutes=45)).date() if local.hour == 0 else today
    cohort = UUID(external_id).int % 7
    full = requested_at is not None or cohort == cohort_day.weekday()
    if time(13, 30) <= local.time() < time(16):
        full = full or cohort == (today - timedelta(days=1)).weekday()
    until = today + timedelta(days=FULL_DEADLINES if full else NEAR_DEADLINES)
    months = []
    for month in months_in_range(today, until):
        row = coverage.get((source, month))
        next_month = (month + timedelta(days=32)).replace(day=1)
        if (
            not _fresh(row, now, timedelta(hours=20), requested_at)
            or date.fromisoformat(row["details"]["start"]) > max(today, month)
            or date.fromisoformat(row["details"]["end_exclusive"]) < min(until, next_month)
        ):
            months.append(month)
    return months


def moodle_rows(months, responses, observed_at):
    if len(months) != len(responses):
        return [], {}
    today = observed_at.astimezone(PORTAL_TZ).date()
    before = today + timedelta(days=90)
    events = {}
    coverage = {}
    for period, response in zip(months, responses, strict=True):
        try:
            if response["error"] is not False:
                continue
            data = response["data"]
            if (data["date"]["year"], data["date"]["mon"]) != (period.year, period.month):
                continue
            weeks = data["weeks"]
            if not isinstance(weeks, list) or not weeks:
                continue
            rows = {}
            days = set()
            month_end = (period + timedelta(days=32)).replace(day=1)
            for week in weeks:
                if not isinstance(week["days"], list) or not week["days"]:
                    raise ValueError
                for day in week["days"]:
                    if type(day["timestamp"]) is not int or not isinstance(day["events"], list):
                        raise ValueError
                    day_date = datetime.fromtimestamp(day["timestamp"], tz=PORTAL_TZ).date()
                    if period <= day_date < month_end:
                        days.add(day_date)
                    for item in day["events"]:
                        if type(item["timesort"]) is not int or type(item["id"]) is not int:
                            raise ValueError
                        date = datetime.fromtimestamp(item["timesort"], tz=PORTAL_TZ).date()
                        if today <= date < before and date.replace(day=1) == period:
                            rows[item["id"]] = item
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            continue
        events.update(rows)
        if len(days) == (month_end - period).days and month_end > today and period < before:
            coverage[period] = {
                "start": max(period, today).isoformat(),
                "end_exclusive": min(month_end, before).isoformat(),
            }
    return list(events.values()), coverage
