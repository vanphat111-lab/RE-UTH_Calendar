from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.infrastructure.jobs import PostgresJobs
from uth_core.infrastructure.lifecycle import remove_user
from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim, Job
from uth_core.modules.retention import CLEANUP, MAINTENANCE, REQUEST_ALL, Action
from uth_core.modules.users import Identity


class PostgresRetention:
    def __init__(
        self,
        engine: AsyncEngine,
        outbox: PostgresDeliveries,
        jobs: PostgresJobs,
        notify: Callable[[str], None],
        evict: Callable[[int], Awaitable[None]],
    ):
        self.engine = engine
        self.outbox = outbox
        self.jobs = jobs
        self.notify = notify
        self.evict = evict

    async def delete_account(self, user: Identity, expected: datetime) -> bool:
        async with self.engine.begin() as conn:
            uid = await conn.scalar(
                text("""
                SELECT u.id FROM users u JOIN school_accounts a ON a.user_id=u.id
                WHERE u.client_id=:client AND u.external_id=:external AND a.updated_at=:expected
                FOR UPDATE OF u,a
            """),
                dict(client=user.client_id, external=user.external_id, expected=expected),
            )
            if uid is None:
                return False
            await remove_user(conn, uid, "USER_REQUESTED")
        await self.evict(uid)
        return True

    async def respond(self, user: Identity, request_id: UUID, action: Action) -> bool:
        # A stale button must not recreate a deleted user via the usual spam upsert.
        async with self.engine.begin() as conn:
            uid = await conn.scalar(
                text("""
                SELECT id FROM users WHERE client_id=:client AND external_id=:recipient FOR UPDATE
            """),
                dict(client=user.client_id, recipient=user.external_id),
            )
            if uid is None:
                return False
            args = dict(uid=uid, request=request_id)
            if not await conn.scalar(
                text("""
                SELECT 1 FROM user_retention WHERE user_id=:uid AND request_id=:request
                AND (expires_at IS NULL OR expires_at>clock_timestamp()) FOR UPDATE
            """),
                args,
            ):
                return False
            if action == "delete":
                await remove_user(conn, uid, "RETENTION_DELETE")
            else:
                await conn.execute(
                    text("""
                    UPDATE user_retention SET last_confirmed_at=clock_timestamp(),
                        request_id=NULL,requested_at=NULL,delivered_at=NULL,expires_at=NULL,
                        blocked_count=0,request_batch=NULL WHERE user_id=:uid
                """),
                    args,
                )
                await conn.execute(
                    text("""
                    DELETE FROM notification_deliveries WHERE client_id=:client AND recipient_id=:recipient
                        AND event_type='retention.requested' AND payload->>'request_id'=:request
                        AND status<>'DELIVERED'
                """),
                    dict(
                        client=user.client_id, recipient=user.external_id, request=str(request_id)
                    ),
                )
        if action == "delete":
            await self.evict(uid)
        return True

    async def stats(self, client: str) -> dict:
        async with self.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text("""
                SELECT count(*) AS total,
                    count(*) FILTER(WHERE r.request_id IS NULL AND last_confirmed_at<=now()-interval '720 hours') AS due,
                    count(*) FILTER(WHERE r.request_id IS NOT NULL AND delivered_at IS NULL) AS awaiting_delivery,
                    count(*) FILTER(WHERE r.expires_at>now()) AS awaiting_confirmation,
                    count(*) FILTER(WHERE r.expires_at<=now()) AS expired,
                    count(*) FILTER(WHERE blocked_count>0) AS blocked,
                    count(*) FILTER(WHERE EXISTS (
                        SELECT FROM notification_deliveries d WHERE d.client_id=u.client_id AND d.recipient_id=u.external_id
                        AND d.event_type='retention.requested' AND d.payload->>'request_id'=r.request_id::text
                        AND d.status='FAILED'
                    )) AS failed
                FROM user_retention r JOIN users u ON u.id=r.user_id WHERE u.client_id=:client
            """),
                        dict(client=client),
                    )
                )
                .mappings()
                .one()
            )
            return dict(row)

    async def submit(self, admin: Identity, kind: str, trace_id: str) -> UUID:
        job = Job(
            kind,
            f"{kind}:{uuid4()}",
            datetime.now(UTC),
            payload=dict(client=admin.client_id, admin=admin.external_id),
            trace_id=trace_id,
        )
        async with self.engine.begin() as conn:
            if kind == REQUEST_ALL:
                # Serialize concurrent rounds before choosing recipients. A later worker
                # can only publish rows that still carry its own batch UUID.
                await conn.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:client,1212))"),
                    dict(client=admin.client_id),
                )
                await self._issue(conn, admin.client_id, job.id, True)
            await self.jobs.insert(conn, job)
        return job.id

    async def _issue(self, conn: AsyncConnection, client: str, batch: UUID, all_users: bool):
        params = dict(client=client, batch=batch, all_users=all_users)
        # Lock in user ID order before touching retention and delivery rows.
        await conn.execute(
            text("""
            WITH targets AS MATERIALIZED (
                SELECT u.id FROM users u JOIN user_retention r ON r.user_id=u.id
                JOIN school_accounts a ON a.user_id=u.id
                WHERE u.client_id=:client AND (:all_users OR
                    (r.request_id IS NULL AND r.last_confirmed_at<=now()-interval '720 hours'))
                ORDER BY u.id FOR UPDATE OF u
            )
            UPDATE user_retention r SET request_id=gen_random_uuid(),requested_at=clock_timestamp(),
                delivered_at=NULL,expires_at=NULL,blocked_count=0,request_batch=:batch
            FROM targets WHERE targets.id=r.user_id AND (:all_users OR
                (r.request_id IS NULL AND r.last_confirmed_at<=now()-interval '720 hours'))
        """),
            params,
        )
        await conn.execute(
            text("""
            DELETE FROM notification_deliveries d USING users u,user_retention r
            WHERE r.user_id=u.id AND r.request_batch=:batch AND u.client_id=:client
              AND d.client_id=u.client_id AND d.recipient_id=u.external_id
              AND d.event_type='retention.requested' AND d.payload->>'request_id'<>r.request_id::text
        """),
            params,
        )

    async def _publish(self, conn: AsyncConnection, client: str, job: Claim) -> int:
        # The request may already be superseded, confirmed or removed when this job resumes.
        result = await conn.execute(
            text("""
            WITH targets AS MATERIALIZED (
                SELECT u.client_id,u.external_id,r.request_id,r.requested_at
                FROM users u JOIN user_retention r ON r.user_id=u.id
                WHERE u.client_id=:client AND r.request_batch=:batch AND r.request_id IS NOT NULL
                AND r.delivered_at IS NULL ORDER BY u.id FOR UPDATE OF u,r
            )
            INSERT INTO notification_deliveries
                (id,client_id,recipient_id,event_type,payload,deduplication_key,status,next_attempt_at,trace_id)
            SELECT gen_random_uuid(),client_id,external_id,'retention.requested',
                jsonb_build_object('request_id',request_id,'requested_at',requested_at,'expires_at',NULL),
                'retention:'||request_id::text,'PENDING',now(),:trace FROM targets
            ON CONFLICT(client_id,deduplication_key) DO NOTHING
        """),
            dict(client=client, batch=job.id, trace=job.trace_id),
        )
        return result.rowcount

    async def _cleanup(self, conn: AsyncConnection, client: str) -> list[int]:
        await conn.execute(text("DELETE FROM retention_receipts WHERE expires_at<=now()"))
        candidates = await conn.execute(
            text("""
            SELECT u.id,r.request_id FROM users u JOIN user_retention r ON u.id=r.user_id
            WHERE u.client_id=:client AND r.expires_at<=now() ORDER BY u.id FOR UPDATE OF u
        """),
            dict(client=client),
        )
        deleted = []
        for uid, request in candidates:
            if await conn.scalar(
                text("""
                SELECT 1 FROM user_retention WHERE user_id=:uid AND request_id=:request
                  AND delivered_at IS NOT NULL AND expires_at<=clock_timestamp() FOR UPDATE
            """),
                dict(uid=uid, request=request),
            ):
                await remove_user(conn, uid, "RETENTION_EXPIRED")
                deleted.append(uid)
        return deleted

    async def run(self, job: Claim) -> None:
        client = job.payload["client"]
        admin = job.payload.get("admin")
        deleted = []
        total = 0
        async with self.engine.begin() as conn:
            # Maintenance locks expired users and then due users. Serialize bulk
            # operations per client to avoid taking those groups in opposite orders.
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:client,1212))"),
                dict(client=client),
            )
            params = dict(id=job.id, attempt=job.attempts, lease=job.lease_until)
            if not await conn.scalar(
                text("""
                SELECT 1 FROM background_jobs WHERE id=:id AND status='PROCESSING'
                AND attempts=:attempt AND lease_until=:lease AND lease_until>clock_timestamp()
                AND NOT (payload ? 'applied') FOR UPDATE
            """),
                params,
            ):
                return
            if job.kind in (CLEANUP, MAINTENANCE):
                deleted = await self._cleanup(conn, client)
                total += len(deleted)
            if job.kind == MAINTENANCE:
                await self._issue(conn, client, job.id, False)
            if job.kind in (REQUEST_ALL, MAINTENANCE):
                total += await self._publish(conn, client, job)
            if admin:
                report = dict(
                    job_id=str(job.id),
                    operation=job.kind,
                    status="COMPLETED",
                    total=total,
                    succeeded=total,
                    failed=0,
                )
                await self.outbox.insert(
                    conn,
                    Delivery(
                        client,
                        admin,
                        "admin.report",
                        report,
                        f"report:{job.id}",
                        trace_id=job.trace_id,
                    ),
                )
            if not await conn.scalar(
                text("""
                UPDATE background_jobs SET payload=payload || '{"applied": true}'::jsonb
                WHERE id=:id AND lease_until>clock_timestamp() RETURNING 1
            """),
                params,
            ):
                raise TimeoutError("Retention lease expired")
        self.notify(client)
        for uid in deleted:
            await self.evict(uid)
