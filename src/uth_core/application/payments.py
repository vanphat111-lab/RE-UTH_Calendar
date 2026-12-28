import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim, Job
from uth_core.modules.payments import (
    CHECK,
    LIFETIME,
    MAX_CHECKS,
    Donation,
    Gateway,
    PaymentError,
    PaymentStore,
)
from uth_core.modules.users import Identity


class Payments:
    def __init__(
        self,
        gateway: Gateway,
        store: PaymentStore,
        admins: dict[str, set[str]],
        wake: Callable[[], None],
        notify: Callable[[str], None],
    ):
        self.gateway = gateway
        self.store = store
        self.admins = admins
        self.wake = wake
        self.notify = notify

    async def create(
        self, uid: int, user: Identity, amount: int, username: str | None, trace_id: str
    ) -> Donation:
        now = int(time.time())
        code = now % 100_000_000
        name = username.replace("@", "") if username else f"User{user.external_id[:4]}"
        description = f"{name} donate to UTH_calendar"[:25]
        url = await self.gateway.create(code, amount, description, now + LIFETIME)
        payload = dict(
            order_code=str(code), amount=amount, client=user.client_id, recipient=user.external_id
        )
        await self.store.track(
            Job(
                CHECK,
                f"{CHECK}:{code}",
                datetime.now(UTC),
                payload=payload,
                user_id=uid,
                max_attempts=MAX_CHECKS,
                trace_id=trace_id,
            )
        )
        self.wake()
        return Donation(str(code), amount, url)

    async def check(self, job: Claim) -> Literal["persisted"]:
        data = job.payload
        code = data["order_code"]
        amount = data["amount"]
        client = data["client"]
        donor = data["recipient"]
        try:
            status = await self.gateway.status(int(code), amount)
        except PaymentError:
            status = None
        if status not in ("PAID", "CANCELLED", "EXPIRED"):
            status = "TIMED_OUT" if job.attempts >= MAX_CHECKS else None
        notices = []
        if status:
            recipients = {donor}
            payload = dict(order_code=code, amount=amount)
            event = "payment.confirmed"
            if status == "PAID":
                recipients.update(self.admins.get(client, ()))
            else:
                event = "payment.closed"
                payload["status"] = status
            for recipient in sorted(recipients):
                notices.append(
                    Delivery(
                        client,
                        recipient,
                        event,
                        payload,
                        f"payment:{code}:{recipient}",
                        trace_id=job.trace_id,
                    )
                )
        if await self.store.record(job, status, notices) and notices:
            self.notify(client)
        return "persisted"
