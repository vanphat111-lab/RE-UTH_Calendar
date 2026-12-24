from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Identity:
    client_id: str
    external_id: str


@dataclass(frozen=True)
class Access:
    user_id: int
    retry_after: int


class Users(Protocol):
    async def consume(self, user: Identity) -> Access: ...
