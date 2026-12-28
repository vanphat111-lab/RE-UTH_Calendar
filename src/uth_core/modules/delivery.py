import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from random import uniform
from typing import Literal, Protocol
from uuid import UUID, uuid4

from jsonschema import Draft202012Validator, FormatChecker

LEASE_SECONDS = 60
MAX_ATTEMPTS = 5
MAX_PENDING_ACKS = 16
_SCHEMA = Path(__file__).resolve().parents[3] / "schemas" / "delivery.schema.json"
_VALIDATORS = {
    name: Draft202012Validator(schema, format_checker=FormatChecker())
    for name, schema in json.loads(_SCHEMA.read_text())["$defs"].items()
}


@dataclass(frozen=True)
class Delivery:
    client_id: str
    recipient_id: str
    event_type: str
    payload: dict = field(repr=False)
    key: str
    expires_at: datetime | None = None
    trace_id: str = field(default_factory=lambda: uuid4().hex)

    def __post_init__(self) -> None:
        if not self.client_id or not self.recipient_id or not self.key:
            raise ValueError("Missing delivery identity")
        if self.expires_at is not None and self.expires_at.utcoffset() is None:
            raise ValueError("Timezone-aware expiry required")
        validator = _VALIDATORS.get(self.event_type)
        if validator is None or not validator.is_valid(self.payload):
            raise ValueError("Invalid delivery event or payload")


@dataclass(frozen=True)
class Frame:
    stream_id: int
    event: str
    data: dict = field(repr=False)

    def encode(self) -> bytes:
        body = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
        return f"id: {self.stream_id}\nevent: {self.event}\ndata: {body}\n\n".encode()


type Outcome = Literal["accepted", "duplicate", "missing", "conflict"]


def retry_delay(attempts: int, retry_after: int = 0) -> float:
    ceiling = min(300, 5 * 2 ** (attempts - 1))
    return max(retry_after, uniform(ceiling / 2, ceiling))


class DeliveryStore(Protocol):
    async def enqueue(self, delivery: Delivery) -> UUID | None: ...
    async def claim(self, client: str) -> Frame | None: ...
    async def acknowledge(self, client: str, delivery_id: UUID, result: dict) -> Outcome: ...
