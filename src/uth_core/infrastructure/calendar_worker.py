import asyncio
from datetime import UTC, datetime, timedelta
from time import monotonic

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.integrations.uth.calendar import Scope, UthCalendar
from uth_core.modules.calendar_scan import (
    LEASE_MINUTES,
    MAX_JOBS_PER_TICK,
    allowed_sources,
    deadline_plan,
    portal_plan,
)
from uth_core.modules.sessions import Provider, RateLimited

log = structlog.get_logger()


class Scanner:
    def __init__(self, engine: AsyncEngine, school: UthCalendar):
        self.engine = engine
        self.school = school
        self.cooldown: dict[str, float] = {}

    async def tick(self, now: datetime):
        sources, allowed = allowed_sources(now)
        if not allowed:
            return
        async with self.engine.begin() as conn:
            jobs = await conn.execute(
                text("""
                WITH due AS (
                    SELECT j.external_id,j.source,s.user_id FROM calendar_scan_jobs j
                    JOIN calendar_subscriptions s USING(external_id)
                    WHERE j.due_at<=now() AND (j.lease_until IS NULL OR j.lease_until<=now())
                      AND s.caldera_enabled AND NOT s.delete_pending
                      AND (CASE WHEN j.source='portal' THEN s.portal_since ELSE s.deadline_since END) IS NOT NULL
                      AND (j.requested_at IS NOT NULL OR j.source=ANY(CAST(:sources AS text[])))
                    ORDER BY j.requested_at IS NULL,j.due_at,j.external_id,j.source
                    LIMIT :limit FOR UPDATE OF j SKIP LOCKED
                )
                UPDATE calendar_scan_jobs j SET lease_until=now()+CAST(:lease AS interval)
                FROM due d WHERE j.external_id=d.external_id AND j.source=d.source
                RETURNING j.*,d.user_id
            """),
                dict(
                    sources=sources, limit=MAX_JOBS_PER_TICK, lease=timedelta(minutes=LEASE_MINUTES)
                ),
            )
        for job in jobs:
            await self.scan(job, now)

    async def scan(self, job, now: datetime):
        source = job.source
        ext = job.external_id
        async with self.engine.connect() as conn:
            if not await conn.scalar(
                text("""
                SELECT 1 FROM calendar_scan_jobs WHERE external_id=:ext AND source=:source
                AND lease_until=:lease AND lease_until>now()
            """),
                dict(ext=ext, source=source, lease=job.lease_until),
            ):
                return
            rows = await conn.execute(
                text("""
                SELECT * FROM calendar_scan_coverage WHERE external_id=:ext
                AND period>=:month
            """),
                dict(ext=ext, month=(now - timedelta(days=32)).date()),
            )
            coverage = {(r["scope"], r["period"]): r for r in rows.mappings()}
        complete = False
        delay = 60
        try:
            plan = (
                portal_plan(now, coverage, job.requested_at)
                if source == "portal"
                else deadline_plan(now, source, str(ext), coverage, job.requested_at)
            )
            if not plan:
                complete = True
                delay = (20 if source == "portal" else 18) * 3600
            elif self.cooldown.get(source, 0) <= monotonic():
                self.cooldown[source] = monotonic() + 20
                async with asyncio.timeout(45):
                    if isinstance(plan, tuple):
                        kind, target = plan
                        needed = [("portal_" + kind, target)]
                        await self.school.schedule(
                            job.user_id, target, Scope.MONTH if kind == "month" else Scope.DAY
                        )
                    else:
                        needed = [(source, d) for d in plan]
                        await self.school.months(job.user_id, Provider(source), plan)
                async with self.engine.connect() as conn:
                    for scope, day in needed:
                        if not await conn.scalar(
                            text("""
                            SELECT 1 FROM calendar_scan_coverage WHERE external_id=:ext
                            AND scope=:scope AND period=:day AND observed_at>=:now
                        """),
                            dict(ext=ext, scope=scope, day=day, now=now),
                        ):
                            delay = 900
                            break
        except RateLimited as exc:
            delay = max(60, min(exc.retry_after, 86400))
            self.cooldown[source] = monotonic() + delay
        except Exception as exc:
            delay = 900
            log.warning("calendar.scan_failed", provider=source, error_type=type(exc).__name__)
        async with self.engine.begin() as conn:
            await conn.execute(
                text("""
                UPDATE calendar_scan_jobs SET lease_until=NULL,
                    due_at=CASE WHEN requested_at IS DISTINCT FROM :requested THEN now()
                        ELSE now()+CAST(:delay AS interval) END,
                    requested_at=CASE WHEN :done AND requested_at IS NOT DISTINCT FROM :requested
                        THEN NULL ELSE requested_at END
                WHERE external_id=:ext AND source=:source AND lease_until=:lease AND lease_until>now()
            """),
                dict(
                    ext=ext,
                    source=source,
                    lease=job.lease_until,
                    requested=job.requested_at,
                    done=complete,
                    delay=timedelta(seconds=delay),
                ),
            )

    async def run(self):
        while True:
            try:
                await self.tick(datetime.now(UTC))
            except Exception as exc:
                log.error("calendar.tick_failed", error_type=type(exc).__name__)
            await asyncio.sleep(60)
