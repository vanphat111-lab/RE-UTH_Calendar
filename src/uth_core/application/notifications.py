from collections.abc import Callable
from datetime import UTC, datetime

from pydantic_core import to_jsonable_python

from uth_core.application.deadlines import Deadlines
from uth_core.application.schedules import Schedules
from uth_core.modules.deadlines import SCHOOL_TZ, Failure
from uth_core.modules.jobs import Claim, PermanentFailure
from uth_core.modules.notifications import ReminderStore, Slot, due_slots
from uth_core.modules.schedule import Day
from uth_core.modules.sessions import SessionError


class Reminders:
    def __init__(
        self,
        store: ReminderStore,
        schedules: Schedules,
        deadlines: Deadlines,
        notify: Callable[[str], None],
    ) -> None:
        self.store = store
        self.schedules = schedules
        self.deadlines = deadlines
        self.notify = notify
        self.planned: datetime | None = None

    async def plan(self, now: datetime) -> bool:
        slots = due_slots(now)
        if not slots or self.planned == slots[0].start:
            return False
        inserted = False
        for slot in slots:
            inserted |= await self.store.plan(slot)
        self.planned = slots[0].start
        return inserted

    async def prepare(self, job: Claim) -> None:
        uid = job.user_id
        source = job.payload.get("source")
        if uid is None or source not in ("portal", "course", "thnn"):
            raise PermanentFailure()
        start = datetime.fromisoformat(job.payload["start"]).astimezone(SCHOOL_TZ)
        slot = Slot(start, source, job.payload.get("batch"))
        if datetime.now(UTC) >= slot.expires or not await self.store.eligible(uid, slot):
            return
        try:
            if source == "portal":
                day = await self.schedules.read(uid, slot.target, weekly=False)
                assert isinstance(day, Day)
                data = dict(
                    date=slot.target, classes=day.classes, allow_mute=slot.target == start.date()
                )
            else:
                result = await self.deadlines.read_source(uid, source, start, 7)
                if isinstance(result, Failure):
                    if result.error.code.endswith(("_TIMEOUT", "_UNAVAILABLE")):
                        raise RuntimeError(result.error.code)
                    raise PermanentFailure()
                data = dict(source=source, start_date=slot.target, days=7, items=result.items)
        except SessionError as exc:
            if str(exc) in {"UTH_TIMEOUT", "UTH_UNAVAILABLE", "UTH_BUSY"}:
                raise
            raise PermanentFailure() from exc
        client = await self.store.publish(job, slot, to_jsonable_python(data))
        if client:
            self.notify(client)
