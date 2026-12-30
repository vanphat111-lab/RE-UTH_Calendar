import json
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.infrastructure.delivery import PostgresDeliveries
from uth_core.modules.delivery import Delivery
from uth_core.modules.jobs import Claim
from uth_core.modules.notifications import REMINDER, Preferences, Slot

ELIGIBLE = """
    (u.banned_until IS NULL OR u.banned_until<=now())
    AND CASE WHEN :portal THEN p.schedule_notifications
         AND p.schedule_muted_date IS DISTINCT FROM CAST(:target AS date)
         ELSE p.deadline_notifications END
"""
RECIPIENT = (
    """
    SELECT u.client_id,u.external_id FROM users u
    JOIN school_accounts a ON a.user_id=u.id JOIN user_preferences p ON p.user_id=u.id
    WHERE u.id=:uid AND u.client_id=ANY(CAST(:clients AS text[])) AND
"""
    + ELIGIBLE
)


def params(slot: Slot) -> dict:
    return dict(portal=slot.source == "portal", target=slot.target)


class PostgresNotifications:
    def __init__(self, engine: AsyncEngine, clients: list[str], outbox: PostgresDeliveries) -> None:
        self.clients = clients
        self.outbox = outbox
        self.engine = engine

    async def settings(
        self,
        uid: int,
        *,
        schedule_enabled: bool | None = None,
        deadline_enabled: bool | None = None,
        mute: date | None = None,
    ) -> Preferences | None:
        query = """
            SELECT schedule_notifications,deadline_notifications,schedule_muted_date
            FROM user_preferences p JOIN school_accounts a USING(user_id)
            WHERE user_id=:uid
        """
        if schedule_enabled is not None or deadline_enabled is not None or mute is not None:
            query = """
                UPDATE user_preferences p SET
                    schedule_notifications=COALESCE(:schedule,p.schedule_notifications),
                    deadline_notifications=COALESCE(:deadline,p.deadline_notifications),
                    schedule_muted_date=COALESCE(:mute,p.schedule_muted_date),
                    updated_at=clock_timestamp()
                FROM school_accounts a WHERE p.user_id=:uid AND a.user_id=p.user_id
                RETURNING schedule_notifications,deadline_notifications,schedule_muted_date
            """
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text(query),
                    dict(uid=uid, schedule=schedule_enabled, deadline=deadline_enabled, mute=mute),
                )
            ).one_or_none()
            return Preferences(*row) if row else None

    async def plan(self, slot: Slot) -> bool:
        # One statement per source. No in-memory list of accounts or per-user round trips.
        async with self.engine.begin() as conn:
            return await self.plan_on(conn, slot, self.clients) > 0

    async def plan_on(self, conn: AsyncConnection, slot: Slot, clients: list[str]) -> int:
        result = await conn.execute(
            text(
                """
            INSERT INTO background_jobs
                (id,user_id,type,payload,status,deduplication_key,max_attempts,run_at,trace_id)
            SELECT gen_random_uuid(),u.id,:kind,CAST(:payload AS jsonb),'PENDING',
                   concat(CAST(:key AS text),':',u.id),3,:start,replace(gen_random_uuid()::text,'-','')
            FROM users u JOIN school_accounts a ON a.user_id=u.id
            JOIN user_preferences p ON p.user_id=u.id
            WHERE u.client_id=ANY(CAST(:clients AS text[])) AND
        """
                + ELIGIBLE
                + """
            ON CONFLICT (deduplication_key) DO NOTHING
        """
            ),
            dict(
                kind=REMINDER,
                key=slot.key,
                start=slot.start,
                clients=clients,
                payload=json.dumps(
                    dict(source=slot.source, start=slot.start.isoformat(), batch=slot.batch)
                ),
                **params(slot),
            ),
        )
        return result.rowcount

    async def eligible(self, uid: int, slot: Slot) -> bool:
        async with self.engine.connect() as conn:
            return bool(
                await conn.scalar(
                    text(RECIPIENT), dict(uid=uid, clients=self.clients, **params(slot))
                )
            )

    async def publish(self, job: Claim, slot: Slot, payload: dict) -> str | None:
        async with self.engine.begin() as conn:
            # Serialize with account replacement and changes committed during the UTH call.
            row = (
                await conn.execute(
                    text(RECIPIENT + " FOR UPDATE OF u,p"),
                    dict(uid=job.user_id, clients=self.clients, **params(slot)),
                )
            ).one_or_none()
            if not row or not await conn.scalar(
                text("""
                SELECT 1 FROM background_jobs WHERE id=:id AND user_id=:uid AND status='PROCESSING'
                AND attempts=:attempt AND lease_until=:lease AND lease_until>clock_timestamp()
                AND clock_timestamp()<:expires FOR UPDATE
            """),
                dict(
                    id=job.id,
                    uid=job.user_id,
                    attempt=job.attempts,
                    lease=job.lease_until,
                    expires=slot.expires,
                ),
            ):
                return None
            delivery = Delivery(
                row.client_id,
                row.external_id,
                "schedule.reminder" if slot.source == "portal" else "deadline.reminder",
                payload,
                f"{slot.key}:{job.user_id}",
                slot.expires,
                job.trace_id,
            )
            inserted = await self.outbox.insert(conn, delivery)
            return row.client_id if inserted else None
