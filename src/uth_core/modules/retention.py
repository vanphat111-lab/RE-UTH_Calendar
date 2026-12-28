from datetime import datetime
from typing import Literal

REQUEST = "retention.requested"
REQUEST_ALL = "retention.request-all"
CLEANUP = "retention.cleanup"
MAINTENANCE = "retention.maintenance"
OPERATIONS = (REQUEST_ALL, CLEANUP, MAINTENANCE)
type Action = Literal["confirm", "delete"]


def delivery_time(result: dict, requested: datetime, now: datetime) -> datetime | None:
    # Older clients send only DELIVERED. Never backdate from the request or first attempt.
    stamp = datetime.fromisoformat(result["delivered_at"]) if "delivered_at" in result else now
    return stamp if stamp.utcoffset() is not None and requested <= stamp <= now else None


def blocked_delay(count: int, retry_after: int) -> int:
    return max((60, 300)[count], retry_after)
