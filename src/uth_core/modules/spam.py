from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from math import ceil

LIMITS = (("minute", 60, 10), ("hour", 3600, 50), ("day", 86400, 80))


@dataclass
class SpamState:
    windows: dict[str, list[int]] = field(default_factory=dict)
    violations: int = 0
    banned_until: datetime | None = None
    reason: str | None = None
    last_violation_at: datetime | None = None

    def consume(self, now: datetime) -> int:
        """Return remaining ban seconds, or zero. Window TTL starts on first use."""
        if self.banned_until and self.banned_until > now:
            return ceil((self.banned_until - now).total_seconds())
        self.banned_until = None
        self.reason = None
        timestamp = int(now.timestamp() * 1_000_000)
        for name, duration, limit in LIMITS:
            count, end = self.windows.get(name, [0, 0])
            if timestamp >= end:
                count, end = 0, timestamp + duration * 1_000_000
            self.windows[name] = [count + 1, end]
            if count + 1 > limit and self.reason is None:
                self.reason = name
        if self.reason is None:
            return 0
        self.violations += 1
        self.last_violation_at = now
        try:
            self.banned_until = now + timedelta(minutes=2 ** min(self.violations, 33))
        except OverflowError:
            self.banned_until = datetime.max.replace(tzinfo=UTC)
        return ceil((self.banned_until - now).total_seconds())
