import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic
from typing import Literal

type Probe = Callable[[], Awaitable[bool]]


@dataclass(frozen=True)
class SourceStatus:
    status: Literal["AVAILABLE", "UNAVAILABLE"]
    latency_ms: int


@dataclass(frozen=True)
class SystemStatus:
    portal: SourceStatus
    course: SourceStatus
    thnn: SourceStatus
    database: SourceStatus


async def measure(probe: Probe) -> SourceStatus:
    started = monotonic()
    try:
        async with asyncio.timeout(3):
            available = await probe()
    except Exception:
        # A single unreachable source must not hide results from the others.
        available = False
    return SourceStatus(
        "AVAILABLE" if available else "UNAVAILABLE", round((monotonic() - started) * 1000)
    )


class Status:
    def __init__(self, *, portal: Probe, course: Probe, thnn: Probe, database: Probe) -> None:
        self.probes = (portal, course, thnn, database)
        self.lock = asyncio.Lock()
        self.cached: SystemStatus | None = None
        self.expires = 0.0

    async def read(self) -> SystemStatus:
        async with self.lock:
            if self.cached is None or monotonic() >= self.expires:
                results = await asyncio.gather(*(measure(p) for p in self.probes))
                self.cached = SystemStatus(*results)
                self.expires = monotonic() + 15
            return self.cached
