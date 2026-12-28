import asyncio
from collections.abc import AsyncIterator
from time import monotonic
from uuid import UUID

import structlog

from uth_core.modules.delivery import Delivery, DeliveryStore, Outcome

log = structlog.get_logger()


class Deliveries:
    def __init__(self, store: DeliveryStore, *, poll: float = 2, heartbeat: float = 20) -> None:
        self.store = store
        self.poll = poll
        self.heartbeat = heartbeat
        self._streams: dict[str, asyncio.Event] = {}

    def connect(self, client: str) -> bool:
        if client in self._streams:
            return False
        self._streams[client] = asyncio.Event()
        return True

    def disconnect(self, client: str) -> None:
        self._streams.pop(client, None)

    def notify(self, client: str) -> None:
        wake = self._streams.get(client)
        if wake:
            wake.set()

    async def enqueue(self, delivery: Delivery) -> UUID | None:
        ident = await self.store.enqueue(delivery)
        if ident:
            self.notify(delivery.client_id)
        return ident

    async def acknowledge(self, client: str, delivery_id: UUID, result: dict) -> Outcome:
        outcome = await self.store.acknowledge(client, delivery_id, result)
        if outcome == "accepted":
            self.notify(client)
        log.info(
            "delivery.ack",
            delivery_id=str(delivery_id),
            attempt_id=result["attempt_id"],
            status=outcome,
        )
        return outcome

    async def stream(self, client: str) -> AsyncIterator[bytes]:
        wake = self._streams[client]
        yield b": connected\n\n"
        deadline = monotonic() + self.heartbeat
        while True:
            wake.clear()
            try:
                frame = await self.store.claim(client)
            except Exception as exc:
                log.error("delivery.stream_failed", error_type=type(exc).__name__)
                return
            if frame:
                log.info(
                    "delivery.claimed",
                    delivery_id=frame.data["delivery_id"],
                    attempt_id=frame.data["attempt_id"],
                    trace_id=frame.data["trace_id"],
                )
                yield frame.encode()
                deadline = monotonic() + self.heartbeat
                continue
            if monotonic() >= deadline:
                yield b": heartbeat\n\n"
                deadline = monotonic() + self.heartbeat
            try:
                async with asyncio.timeout(min(self.poll, deadline - monotonic())):
                    await wake.wait()
            except TimeoutError:
                pass
