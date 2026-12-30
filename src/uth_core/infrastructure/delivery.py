import json
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.infrastructure.lifecycle import remove_user
from uth_core.modules.delivery import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    MAX_PENDING_ACKS,
    Delivery,
    Frame,
    Outcome,
    retry_delay,
)
from uth_core.modules.retention import REQUEST, blocked_delay, delivery_time


class PostgresDeliveries:
    def __init__(
        self, engine: AsyncEngine, evict: Callable[[int], Awaitable[None]] | None = None
    ) -> None:
        self.evict = evict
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
                      AND (event_type<>'retention.requested' OR EXISTS (
                          SELECT FROM users u JOIN user_retention r ON r.user_id=u.id
                          WHERE u.client_id=notification_deliveries.client_id
                            AND u.external_id=notification_deliveries.recipient_id
                            AND r.request_id::text=payload->>'request_id' AND r.delivered_at IS NULL
                      ))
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
                    lease_until=now()+make_interval(secs=>:lease + CASE WHEN d.event_type='deadline.reminder'
                        THEN 2*(coalesce(jsonb_array_length(d.payload->'items'),0)
                          +coalesce(jsonb_array_length(d.payload->'course'->'items'),0)
                          +coalesce(jsonb_array_length(d.payload->'thnn'->'items'),0)) ELSE 0 END),next_attempt_at=NULL,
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
        deleted = None
        params = dict(client=client, id=delivery_id)
        async with self.engine.begin() as conn:
            # Use the same lock order as confirm, request-all, cleanup and account replacement.
            uid = await conn.scalar(
                text("""
                SELECT u.id FROM users u JOIN notification_deliveries d
                  ON d.client_id=u.client_id AND d.recipient_id=u.external_id
                WHERE d.id=:id AND d.client_id=:client AND d.event_type='retention.requested'
                FOR UPDATE OF u
            """),
                params,
            )
            row = (
                await conn.execute(
                    text("""
                SELECT event_type,payload,status,attempt_id,attempts,last_result,expires_at
                FROM notification_deliveries WHERE client_id=:client AND id=:id FOR UPDATE
            """),
                    dict(client=client, id=delivery_id),
                )
            ).one_or_none()
            if row is None:
                receipt = await conn.scalar(
                    text("""
                    SELECT result FROM retention_receipts WHERE delivery_id=:id AND client_id=:client
                      AND expires_at>now()
                """),
                    params,
                )
                if receipt is None:
                    return "missing"
                return "duplicate" if receipt == result else "conflict"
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
            delivered = now if status == "DELIVERED" else None
            if row.event_type == REQUEST:
                current = (
                    await conn.execute(
                        text("""
                    SELECT requested_at,blocked_count FROM user_retention
                    WHERE user_id=:uid AND request_id::text=:request AND delivered_at IS NULL FOR UPDATE
                """),
                        dict(uid=uid, request=row.payload["request_id"]),
                    )
                ).one_or_none()
                if not current:
                    return "conflict"
                if delivered:
                    delivered = delivery_time(result, current.requested_at, now)
                    if delivered is None:
                        return "conflict"
                    await conn.execute(
                        text("""
                        UPDATE user_retention SET delivered_at=:stamp,expires_at=CAST(:stamp AS timestamptz)+interval '48 hours',
                            blocked_count=0 WHERE user_id=:uid
                    """),
                        dict(uid=uid, stamp=delivered),
                    )
                elif result["status"] == "RETRYABLE_FAILURE" and error.get("code") == "BOT_BLOCKED":
                    if current.blocked_count == 2:
                        await conn.execute(
                            text("""
                            INSERT INTO retention_receipts(delivery_id,client_id,result)
                            VALUES (:id,:client,CAST(:result AS jsonb))
                        """),
                            dict(**params, result=json.dumps(result)),
                        )
                        await remove_user(conn, uid, "BOT_BLOCKED")
                        deleted = uid
                    else:
                        await conn.execute(
                            text("""
                            UPDATE user_retention SET blocked_count=blocked_count+1 WHERE user_id=:uid
                        """),
                            dict(uid=uid),
                        )
                        if delay is not None:
                            delay = blocked_delay(
                                current.blocked_count, error.get("retry_after", 0)
                            )
            elif "delivered_at" in result:
                return "conflict"
            if deleted is None:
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
                        delivered=delivered,
                        delay=delay,
                        id=delivery_id,
                    ),
                )
        if deleted is not None and self.evict:
            await self.evict(deleted)
        return "accepted"
