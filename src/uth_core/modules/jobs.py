from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Job:
    kind: str
    key: str
    run_at: datetime
    payload: dict = field(default_factory=dict, repr=False)
    user_id: int | None = None
    max_attempts: int = 3
    trace_id: str = field(default_factory=lambda: uuid4().hex)
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if (
            self.run_at.utcoffset() is None
            or self.max_attempts < 1
            or not self.key
            or not self.kind
        ):
            raise ValueError("Invalid job")


@dataclass(frozen=True)
class Claim:
    id: UUID
    kind: str
    user_id: int | None
    payload: dict = field(repr=False)
    trace_id: str
    attempts: int
    lease_until: datetime


class PermanentFailure(Exception):
    """The job cannot succeed by retrying."""


type Handler = Callable[[Claim], Awaitable[Literal["persisted"] | None]]


class JobStore(Protocol):
    async def enqueue(self, job: Job) -> bool: ...
    async def claim(self, kinds: list[str], limit: int, lease_seconds: int) -> list[Claim]: ...
    async def finish(self, claim: Claim, error: str | None, retry: bool) -> str | None: ...
