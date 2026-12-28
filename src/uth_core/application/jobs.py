import asyncio

import structlog

from uth_core.modules.jobs import Claim, Handler, Job, JobStore, PermanentFailure

log = structlog.get_logger()


class Worker:
    """Bounded batches. Durable rows survive a missed wakeup or a cancelled batch."""

    def __init__(
        self,
        store: JobStore,
        handlers: dict[str, Handler],
        *,
        concurrency: int = 4,
        poll_seconds: float = 5,
        lease_seconds: int = 60,
    ) -> None:
        self.store = store
        self.handlers = handlers
        self.concurrency = concurrency
        self.poll_seconds = poll_seconds
        self.lease_seconds = lease_seconds
        self.wake = asyncio.Event()
        self.stopping = False
        self.task: asyncio.Task[None] | None = None

    async def enqueue(self, job: Job) -> bool:
        inserted = await self.store.enqueue(job)
        if inserted:
            self.wake.set()
        return inserted

    async def _execute(self, job: Claim) -> None:
        with structlog.contextvars.bound_contextvars(
            trace_id=job.trace_id, job_id=str(job.id), operation=job.kind, attempt=job.attempts
        ):
            error = None
            retry = False
            try:
                async with asyncio.timeout(self.lease_seconds * 0.8):
                    # Some handlers commit a new job state atomically with deliveries.
                    if await self.handlers[job.kind](job) == "persisted":
                        return
            except Exception as exc:
                error = type(exc).__name__
                retry = not isinstance(exc, PermanentFailure)
            try:
                status = await self.store.finish(job, error, retry)
            except Exception as exc:
                log.error("job.finish_failed", error_type=type(exc).__name__)
                return
            if status is None:
                log.warning("job.lease_lost")
            elif error:
                log.warning("job.failed", status=status, error_type=error)
            else:
                log.info("job.completed", status=status)

    async def batch(self) -> int:
        if self.stopping:
            return 0
        jobs = await self.store.claim(list(self.handlers), self.concurrency, self.lease_seconds)
        async with asyncio.TaskGroup() as group:
            for job in jobs:
                group.create_task(self._execute(job))
        return len(jobs)

    async def _run(self) -> None:
        while not self.stopping:
            self.wake.clear()
            try:
                if await self.batch():
                    continue
            except Exception as exc:
                log.error("job.claim_failed", error_type=type(exc).__name__)
            if not self.stopping:
                try:
                    async with asyncio.timeout(self.poll_seconds):
                        await self.wake.wait()
                except TimeoutError:
                    pass

    def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("Worker already started")
        self.task = asyncio.create_task(self._run(), name="core-jobs")

    async def close(self, grace: float = 10) -> None:
        self.stopping = True
        self.wake.set()
        if self.task is not None:
            _, pending = await asyncio.wait([self.task], timeout=grace)
            for task in pending:
                task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
