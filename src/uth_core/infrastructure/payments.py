from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.infrastructure.jobs import PostgresJobs
from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim, Job
from uth_core.modules.payments import INTERVAL, PaymentError


class PostgresPayments:
    def __init__(self, engine: AsyncEngine, jobs: PostgresJobs, outbox: PostgresDeliveries):
        self.engine = engine
        self.jobs = jobs
        self.outbox = outbox

    async def track(self, job: Job) -> None:
        try:
            async with self.engine.begin() as conn:
                if not await conn.scalar(
                    text("SELECT id FROM users WHERE id=:uid FOR UPDATE"), dict(uid=job.user_id)
                ):
                    raise PaymentError("ACCOUNT_CHANGED", 409)
                if not await self.jobs.insert(conn, job):
                    raise PaymentError("PAYOS_ORDER_CONFLICT", 409)
        except SQLAlchemyError:
            # The external order may already exist. Do not retry creation.
            raise PaymentError("PAYOS_TRACKING_FAILED", 503) from None

    async def record(self, job: Claim, status: str | None, deliveries: list[Delivery]) -> bool:
        # Always lock the user before the job, in the same order as account deletion.
        async with self.engine.begin() as conn:
            if not await conn.scalar(
                text("""
                SELECT id FROM users WHERE id=:uid AND client_id=:client AND external_id=:recipient
                FOR UPDATE
            """),
                dict(
                    uid=job.user_id,
                    client=job.payload["client"],
                    recipient=job.payload["recipient"],
                ),
            ):
                return False
            saved = await conn.scalar(
                text("""
                UPDATE background_jobs SET
                    status=CASE WHEN :final THEN 'COMPLETED' ELSE 'PENDING' END,
                    lease_until=NULL,completed_at=CASE WHEN :final THEN clock_timestamp() END,
                    run_at=CASE WHEN :final THEN run_at ELSE clock_timestamp()+make_interval(secs=>:delay) END,
                    last_error=NULL,
                    payload=CASE WHEN :final THEN payload || jsonb_build_object('result',CAST(:result AS text))
                        ELSE payload END
                WHERE id=:id AND user_id=:uid AND status='PROCESSING' AND attempts=:attempt
                    AND lease_until=:lease AND lease_until>clock_timestamp() RETURNING id
            """),
                dict(
                    final=status is not None,
                    delay=INTERVAL,
                    result=status,
                    id=job.id,
                    uid=job.user_id,
                    attempt=job.attempts,
                    lease=job.lease_until,
                ),
            )
            if not saved:
                return False
            for notice in deliveries:
                await self.outbox.insert(conn, notice)
            return True
