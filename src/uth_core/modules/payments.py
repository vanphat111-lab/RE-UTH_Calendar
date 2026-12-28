from dataclasses import dataclass
from typing import Protocol

from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim, Job

CHECK = "payment.check"
INTERVAL = 10
MAX_CHECKS = 1 + 90
LIFETIME = 900
MIN_AMOUNT = 2000


@dataclass(frozen=True)
class Donation:
    order_code: str
    amount: int
    payment_url: str


class PaymentError(Exception):
    def __init__(self, code: str, status: int = 502):
        super().__init__(code)
        self.status = status


class Gateway(Protocol):
    async def create(self, code: int, amount: int, description: str, expires: int) -> str: ...
    async def status(self, code: int, amount: int) -> str: ...


class PaymentStore(Protocol):
    async def track(self, job: Job) -> None: ...
    async def record(self, job: Claim, status: str | None, deliveries: list[Delivery]) -> bool: ...
