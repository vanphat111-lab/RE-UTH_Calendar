from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, Protocol

from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.jobs import Claim


@dataclass(frozen=True)
class Preferences:
    schedule_enabled: bool
    deadline_enabled: bool
    schedule_muted_date: date | None


class PreferencesStore(Protocol):
    async def settings(
        self,
        uid: int,
        *,
        schedule_enabled: bool | None = None,
        deadline_enabled: bool | None = None,
        mute: date | None = None,
    ) -> Preferences | None: ...


REMINDER = "notifications.prepare"


@dataclass(frozen=True)
class Slot:
    start: datetime
    source: Literal["portal", "course", "thnn"]
    batch: str | None = None

    @property
    def target(self) -> date:
        tomorrow = self.batch is None and self.source == "portal" and self.start.hour == 19
        return self.start.date() + timedelta(days=int(tomorrow))

    @property
    def expires(self) -> datetime:
        if self.batch:
            return (self.start + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
        # Stop before the next reminder or the end of the local day.
        return self.start + timedelta(hours={5: 7, 12: 5, 17: 2, 19: 5}[self.start.hour])

    @property
    def key(self) -> str:
        if self.batch:
            return f"{REMINDER}:{self.source}:admin:{self.batch}"
        return f"{REMINDER}:{self.source}:{self.start.isoformat()}"


def due_slots(now: datetime) -> list[Slot]:
    local = now.astimezone(SCHOOL_TZ)
    if local.hour not in (5, 12, 17, 19) or local.minute >= 15:
        return []
    start = local.replace(minute=0, second=0, microsecond=0)
    slots = [Slot(start, "portal")]
    if start.hour == 19 and start.weekday() == 0:
        slots.extend([Slot(start, "course"), Slot(start, "thnn")])
    return slots


class ReminderStore(Protocol):
    async def plan(self, slot: Slot) -> bool: ...
    async def eligible(self, uid: int, slot: Slot) -> bool: ...
    async def publish(self, job: Claim, slot: Slot, payload: dict) -> str | None: ...
