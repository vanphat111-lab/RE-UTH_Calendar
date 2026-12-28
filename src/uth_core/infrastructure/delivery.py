import json
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.modules.delivery import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    MAX_PENDING_ACKS,
    Delivery,
    Frame,
    Outcome,
    retry_delay,
)


class PostgresDeliveries:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def insert(self, conn: AsyncConnection, delivery: Delivery) -> UUID | None:
        """Insert alongside business data. Notify the stream only after commit."""
        return await conn.scalar(
            text("""
            INSERT INTO notification_deliveries
                (id,client_id,recipient_id,event_type,payload,deduplication_key,status,
                 next_attempt_at,expires_at,trace_id)
            VALUES (:id,:client,:recipient,:event,CAST(:payload AS jsonb),:key,'PENDING',
                    now(),:expiry,:trace)
            ON CONFLICT (client_id,deduplication_key) DO NOTHING RETURNING id
        """),
            dict(
                id=uuid4(),
                client=delivery.client_id,
                recipient=delivery.recipient_id,
                event=delivery.event_type,
                payload=json.dumps(delivery.payload, allow_nan=False),
                key=delivery.key,
                expiry=delivery.expires_at,
                trace=delivery.trace_id,
            ),
        )

    async def enqueue(self, delivery: Delivery) -> UUID | None:
        async with self.engine.begin() as conn:
            return await self.insert(conn, delivery)

    async def expire(self) -> None:
        """Finalize expired messages even when no frontend is connected."""
        async with self.engine.begin() as conn:
            await conn.execute(
                text("""
                UPDATE notification_deliveries
                SET status=CASE WHEN expires_at<=now() THEN 'EXPIRED' ELSE 'FAILED' END,
                    next_attempt_at=NULL,lease_until=NULL
                WHERE (status IN ('PENDING','RETRY_WAIT','IN_FLIGHT') AND expires_at<=now())
                   OR (status='IN_FLIGHT' AND lease_until<=now() AND attempts>=:maximum)
            """),
                {"maximum": MAX_ATTEMPTS},
            )

    async def claim(self, client: str) -> Frame | None:
        # A single stream per client pulls one frame at a time, without a RAM backlog.
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text("""
                WITH due AS (
                    SELECT id FROM notification_deliveries
                    WHERE client_id=:client AND attempts<:maximum
                      AND (expires_at IS NULL OR expires_at>now())
                      AND ((status IN ('PENDING','RETRY_WAIT')
                            AND (next_attempt_at IS NULL OR next_attempt_at<=now()))
                           OR (status='IN_FLIGHT' AND lease_until<=now()))
                      AND (event_type NOT IN ('schedule.reminder','deadline.reminder') OR EXISTS (
                          SELECT 1 FROM users u
                          JOIN school_accounts a ON a.user_id=u.id
                          JOIN user_preferences p ON p.user_id=u.id
                          WHERE u.client_id=notification_deliveries.client_id
                            AND u.external_id=notification_deliveries.recipient_id
                            AND (u.banned_until IS NULL OR u.banned_until<=now())
                            AND CASE WHEN event_type='schedule.reminder'
                                THEN p.schedule_notifications AND
                                    to_char(p.schedule_muted_date,'YYYY-MM-DD') IS DISTINCT FROM payload->>'date'
                                ELSE p.deadline_notifications END
                      ))
                      AND (SELECT count(*) FROM notification_deliveries
                           WHERE client_id=:client AND status='IN_FLIGHT'
                             AND lease_until>now() AND (expires_at IS NULL OR expires_at>now())) < :capacity
                    ORDER BY stream_id LIMIT 1 FOR UPDATE SKIP LOCKED
                )
                UPDATE notification_deliveries d
                SET status='IN_FLIGHT',attempts=attempts+1,attempt_id=:attempt,
                    lease_until=now()+make_interval(secs=>:lease),next_attempt_at=NULL,
                    last_result=NULL,last_error=NULL
                FROM due WHERE d.id=due.id RETURNING d.*
            """),
                    dict(
                        client=client,
                        maximum=MAX_ATTEMPTS,
                        capacity=MAX_PENDING_ACKS,
                        lease=LEASE_SECONDS,
                        attempt=uuid4(),
                    ),
                )
            ).one_or_none()
        if row is None:
            return None
        return Frame(
            row.stream_id,
            row.event_type,
            dict(
                delivery_id=str(row.id),
                attempt_id=str(row.attempt_id),
                recipient_id=row.recipient_id,
                schema_version=row.schema_version,
                created_at=row.created_at.isoformat(),
                expires_at=row.expires_at.isoformat() if row.expires_at else None,
                trace_id=row.trace_id,
                payload=row.payload,
            ),
        )

    async def acknowledge(self, client: str, delivery_id: UUID, result: dict) -> Outcome:
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text("""
                SELECT status,attempt_id,attempts,last_result,expires_at
                FROM notification_deliveries WHERE client_id=:client AND id=:id FOR UPDATE
            """),
                    dict(client=client, id=delivery_id),
                )
            ).one_or_none()
            if row is None:
                return "missing"
            if str(row.attempt_id) != result["attempt_id"]:
                return "conflict"
            if row.last_result is not None:
                return "duplicate" if row.last_result == result else "conflict"
            if row.status != "IN_FLIGHT":
                return "conflict"
            now = await conn.scalar(text("SELECT clock_timestamp()"))
            if row.expires_at and row.expires_at <= now:
                await conn.execute(
                    text("""
                    UPDATE notification_deliveries SET status='EXPIRED',lease_until=NULL WHERE id=:id
                """),
                    {"id": delivery_id},
                )
                return "conflict"
            error = result.get("error", {})
            delay = None
            status = "FAILED"
            if result["status"] == "DELIVERED":
                status = "DELIVERED"
            elif result["status"] == "RETRYABLE_FAILURE" and row.attempts < MAX_ATTEMPTS:
                delay = retry_delay(row.attempts, error.get("retry_after", 0))
                status = "RETRY_WAIT"
            await conn.execute(
                text("""
                UPDATE notification_deliveries
                SET status=:status,lease_until=NULL,last_result=CAST(:result AS jsonb),
                    last_error=:error,delivered_at=:delivered,
                    next_attempt_at=clock_timestamp()+make_interval(secs=>:delay)
                WHERE id=:id
            """),
                dict(
                    status=status,
                    result=json.dumps(result),
                    error=error.get("code"),
                    delivered=now if status == "DELIVERED" else None,
                    delay=delay,
                    id=delivery_id,
                ),
            )
            return "accepted"
