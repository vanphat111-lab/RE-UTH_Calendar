import asyncio
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Protocol

from uth_core.application.accounts import Accounts
from uth_core.modules.schedule import Day, Weather, Week, lesson, lesson_date
from uth_core.modules.sessions import SessionError


class Calendar(Protocol):
    async def schedule(self, user_id: int, target: date) -> list[dict[str, Any]]: ...
    async def week(self, user_id: int, target: date) -> list[dict[str, Any]]: ...


class Forecast(Protocol):
    async def hourly(self, campus: str) -> dict[str, Weather]: ...


class Schedules:
    def __init__(self, accounts: Accounts, calendar: Calendar | None, forecast: Forecast) -> None:
        self.accounts = accounts
        self.calendar = calendar
        self.forecast = forecast

    async def read(self, user_id: int, target: date, *, weekly: bool) -> Day | Week:
        revision = await self.accounts.status(user_id)
        if revision is None:
            raise SessionError("ACCOUNT_NOT_LINKED")
        if self.calendar is None:
            raise SessionError("UTH_NOT_CONFIGURED")
        if weekly:
            monday = target - timedelta(days=target.weekday())
            days = [Day(monday + timedelta(days=i), []) for i in range(7)]
            for row in await self.calendar.week(user_id, target):
                offset = (lesson_date(row) - monday).days
                if not 0 <= offset < 7:
                    raise SessionError("INVALID_SCHEDULE_DATE")
                days[offset].classes.append(lesson(row))
            result = Week(monday, days[-1].date, days)
        else:
            rows = await self.calendar.schedule(user_id, target)
            classes = []
            for row in rows:
                if row.get("ngayBatDauHoc") and lesson_date(row) != target:
                    raise SessionError("INVALID_SCHEDULE_DATE")
                classes.append(lesson(row))
            result = Day(target, classes)
            await self._weather(result)
        if revision != await self.accounts.status(user_id):
            raise SessionError("ACCOUNT_CHANGED")
        return result

    async def _weather(self, day: Day) -> None:
        campuses = {item.campus for item in day.classes if item.campus and item.start_time}
        forecasts = dict(
            zip(
                campuses,
                await asyncio.gather(*(self.forecast.hourly(c) for c in campuses)),
                strict=True,
            )
        )
        for i, item in enumerate(day.classes):
            if item.campus and item.start_time:
                key = f"{day.date} {item.start_time[:2]}:00"
                day.classes[i] = replace(item, weather=forecasts[item.campus].get(key))
