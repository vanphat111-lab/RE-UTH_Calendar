from dataclasses import dataclass
from datetime import date
from typing import Protocol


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
