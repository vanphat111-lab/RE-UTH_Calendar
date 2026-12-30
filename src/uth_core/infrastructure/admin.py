import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.infrastructure.jobs import PostgresJobs
from uth_core.infrastructure.notifications import PostgresNotifications
from uth_core.integrations.weather import COORDINATES, WeatherApi
from uth_core.modules.admin import BROADCAST, DEADLINES, OPERATIONS, PORTAL, WEATHER
from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim, Job, PermanentFailure
from uth_core.modules.notifications import Slot
from uth_core.modules.users import Identity


class PostgresAdmin:
    def __init__(
        self,
        engine: AsyncEngine,
        jobs: PostgresJobs,
        outbox: PostgresDeliveries,
        preferences: PostgresNotifications,
        weather: WeatherApi,
        admins: dict[str, set[str]],
        notify: Callable[[str], None],
    ):
        self.engine = engine
        self.jobs = jobs
        self.outbox = outbox
        self.preferences = preferences
        self.weather = weather
        self.admins = admins
        self.notify = notify

    async def stats(self, client: str) -> dict:
        async with self.engine.connect() as conn:
            row = await conn.execute(
                text("""
                SELECT count(*) AS total, count(a.user_id) AS registered,
                count(*) FILTER (WHERE a.user_id IS NOT NULL AND p.schedule_notifications) AS schedule_enabled,
                count(*) FILTER (WHERE a.user_id IS NOT NULL AND p.deadline_notifications) AS deadline_enabled,
                count(r.request_id) AS retention_pending
                FROM users u LEFT JOIN school_accounts a ON u.id=a.user_id
                LEFT JOIN user_preferences p ON u.id=p.user_id
                LEFT JOIN user_retention r ON u.id=r.user_id WHERE u.client_id=:client
            """),
                dict(client=client),
            )
            return dict(row.mappings().one())

    async def feedback(self, user: Identity, message: str, trace: str) -> bool:
        recipients = self.admins.get(user.client_id)
        if not recipients:
            return False
        batch = uuid4()
        async with self.engine.begin() as conn:
            for recipient in sorted(recipients):
                await self.outbox.insert(
                    conn,
                    Delivery(
                        user.client_id,
                        recipient,
                        "admin.feedback",
                        dict(message=message, sender_id=user.external_id),
                        f"feedback:{batch}:{recipient}",
                        trace_id=trace,
                    ),
                )
        self.notify(user.client_id)
        return True

    async def submit(self, user: Identity, kind: str, trace: str, content: str | None) -> UUID:
        ident = uuid4()
        payload = dict(client=user.client_id, admin=user.external_id, content=content)
        await self.jobs.enqueue(
            Job(kind, f"{kind}:{ident}", datetime.now(UTC), payload, trace_id=trace, id=ident)
        )
        return ident

    async def broadcast(self, conn: AsyncConnection, job: Claim) -> int:
        # Lock recipients in ID order so account replacement can remove pending messages.
        result = await conn.execute(
            text("""
            INSERT INTO notification_deliveries
                (id,client_id,recipient_id,event_type,payload,deduplication_key,status,trace_id)
            SELECT gen_random_uuid(),client_id,external_id,'admin.broadcast',
                jsonb_build_object('content',CAST(:content AS text)),CAST(:prefix AS text)||id,'PENDING',:trace
            FROM (SELECT id,client_id,external_id FROM users WHERE client_id=:client
                  ORDER BY id FOR SHARE) recipients
            ON CONFLICT (client_id,deduplication_key) DO NOTHING
        """),
            dict(
                client=job.payload["client"],
                content=job.payload["content"],
                prefix=f"broadcast:{job.id}:",
                trace=job.trace_id,
            ),
        )
        return result.rowcount

    async def run(self, job: Claim) -> Literal["persisted"]:
        client = job.payload["client"]
        admin = job.payload["admin"]
        if job.kind not in OPERATIONS or admin not in self.admins.get(client, ()):
            raise PermanentFailure()
        succeeded = failed = 0
        if job.kind == WEATHER:
            forecasts = await asyncio.gather(
                *(self.weather.hourly(c, refresh=True) for c in COORDINATES), return_exceptions=True
            )
            succeeded = sum(isinstance(f, dict) and bool(f) for f in forecasts)
            failed = len(forecasts) - succeeded

        # Commit the whole fan-out, report and job together. Recovery sees all or none.
        async with self.engine.begin() as conn:
            if not await conn.scalar(
                text("""
                SELECT 1 FROM background_jobs WHERE id=:id AND status='PROCESSING'
                AND attempts=:attempt AND lease_until=:lease AND lease_until>clock_timestamp()
                FOR UPDATE
            """),
                dict(id=job.id, attempt=job.attempts, lease=job.lease_until),
            ):
                return "persisted"
            if job.kind == BROADCAST:
                succeeded = await self.broadcast(conn, job)
            elif job.kind in (PORTAL, DEADLINES):
                now = datetime.now(SCHOOL_TZ)
                slots = (
                    [Slot(now, "portal", str(job.id))]
                    if job.kind == PORTAL
                    else [Slot(now, "course", str(job.id)), Slot(now, "thnn", str(job.id))]
                )
                for slot in slots:
                    succeeded += await self.preferences.plan_on(conn, slot, [client])
            status = "COMPLETED" if not failed else "PARTIAL" if succeeded else "FAILED"
            report = dict(
                job_id=str(job.id),
                operation=job.kind,
                status=status,
                total=succeeded + failed,
                succeeded=succeeded,
                failed=failed,
            )
            await self.outbox.insert(
                conn,
                Delivery(
                    client, admin, "admin.report", report, f"report:{job.id}", trace_id=job.trace_id
                ),
            )
            await conn.execute(
                text("""
                UPDATE background_jobs SET status=:status,completed_at=now(),lease_until=NULL,
                       payload=payload-'content' WHERE id=:id
            """),
                dict(id=job.id, status="FAILED" if status == "FAILED" else "COMPLETED"),
            )
        self.notify(client)
        return "persisted"
