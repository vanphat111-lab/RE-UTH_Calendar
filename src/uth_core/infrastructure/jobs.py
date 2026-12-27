import json
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.modules.jobs import Claim, Job


class PostgresJobs:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def insert(self, conn: AsyncConnection, job: Job) -> bool:
        """Can participate in a business transaction. Signal the worker only after commit."""
        inserted = await conn.scalar(
            text("""
            INSERT INTO background_jobs
                (id,user_id,type,payload,status,deduplication_key,max_attempts,run_at,trace_id)
            VALUES (:id,:uid,:kind,CAST(:payload AS jsonb),'PENDING',:key,:maximum,:due,:trace)
            ON CONFLICT (deduplication_key) DO NOTHING RETURNING id
        """),
            dict(
                id=uuid4(),
                uid=job.user_id,
                kind=job.kind,
                payload=json.dumps(job.payload),
                key=job.key,
                maximum=job.max_attempts,
                due=job.run_at,
                trace=job.trace_id,
            ),
        )
        return inserted is not None

    async def enqueue(self, job: Job) -> bool:
        async with self.engine.begin() as conn:
            return await self.insert(conn, job)

    async def claim(self, kinds: list[str], limit: int, lease_seconds: int) -> list[Claim]:
        if limit < 1 or lease_seconds < 1:
            raise ValueError("Positive claim size and lease required")
        async with self.engine.begin() as conn:
            result = await conn.execute(
                text("""
                WITH due AS (
                    SELECT id FROM background_jobs
                    WHERE type=ANY(CAST(:kinds AS text[])) AND (
                        (status='PENDING' AND run_at<=now()) OR
                        (status='PROCESSING' AND lease_until<=now()))
                    ORDER BY run_at,id LIMIT :count FOR UPDATE SKIP LOCKED
                )
                UPDATE background_jobs j SET
                    status=CASE WHEN attempts>=max_attempts THEN 'FAILED' ELSE 'PROCESSING' END,
                    attempts=CASE WHEN attempts>=max_attempts THEN attempts ELSE attempts+1 END,
                    lease_until=CASE WHEN attempts<max_attempts THEN
                        clock_timestamp()+make_interval(secs=>:lease) END,
                    completed_at=CASE WHEN attempts>=max_attempts THEN clock_timestamp() END,
                    last_error=CASE WHEN status='PROCESSING' THEN 'LEASE_EXPIRED' ELSE last_error END
                FROM due WHERE j.id=due.id
                RETURNING j.id,j.type,j.user_id,j.payload,j.trace_id,j.attempts,j.lease_until
            """),
                {"kinds": kinds, "count": limit, "lease": lease_seconds},
            )
            return [
                Claim(r.id, r.type, r.user_id, r.payload, r.trace_id, r.attempts, r.lease_until)
                for r in result
                if r.lease_until is not None
            ]

    async def finish(self, claim: Claim, error: str | None, retry: bool) -> str | None:
        """Fence stale workers, even after expiry but before another worker claims the row."""
        delay = min(300, 5 * 2 ** min(claim.attempts - 1, 6))
        async with self.engine.begin() as conn:
            return await conn.scalar(
                text("""
                UPDATE background_jobs SET
                    status=CASE WHEN CAST(:error AS text) IS NULL THEN 'COMPLETED'
                        WHEN :retry AND attempts<max_attempts THEN 'PENDING' ELSE 'FAILED' END,
                    run_at=CASE WHEN :retry AND attempts<max_attempts THEN
                        clock_timestamp()+make_interval(secs=>:delay) ELSE run_at END,
                    completed_at=CASE WHEN :retry AND attempts<max_attempts THEN NULL
                        ELSE clock_timestamp() END,
                    lease_until=NULL,last_error=:error
                WHERE id=:id AND status='PROCESSING' AND attempts=:attempt
                  AND lease_until=:until AND lease_until>clock_timestamp()
                RETURNING status
            """),
                dict(
                    error=error,
                    retry=retry and error is not None,
                    delay=delay,
                    id=claim.id,
                    attempt=claim.attempts,
                    until=claim.lease_until,
                ),
            )
