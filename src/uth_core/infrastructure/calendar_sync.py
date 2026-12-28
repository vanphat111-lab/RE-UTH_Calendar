import asyncio
import json
from datetime import timedelta

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.application.calendar import Calendar
from uth_core.integrations.caldera import CalendarError
from uth_core.modules.calendar_events import upsert_change

log = structlog.get_logger()


class Publisher:
    """One publisher per Core process. Never hold a transaction over an HTTP call."""

    def __init__(self, engine: AsyncEngine, calendar: Calendar):
        self.calendar = calendar
        self.engine = engine
        self.client = calendar.client

    async def reserve(self):
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text("""
                SELECT s.* FROM calendar_subscriptions s
                WHERE NOT delete_pending AND caldera_enabled AND
                (retry_at<=now() OR (retry_at IS NULL AND failures=0))
                AND (pending_batch IS NOT NULL OR EXISTS (
                    SELECT FROM calendar_events e WHERE e.external_id=s.external_id
                    AND e.mode='authorized' AND NOT e.published AND
                    ((e.source='portal' AND portal_since IS NOT NULL)
                      OR (e.source='deadline' AND deadline_since IS NOT NULL))
                    AND NOT EXISTS (SELECT FROM calendar_portal_duplicates d
                        WHERE d.external_id=e.external_id AND d.duplicate_uid=e.uid)
                ) OR (portal_since IS NOT NULL AND EXISTS (
                    SELECT FROM calendar_portal_duplicates d
                    JOIN calendar_events k ON k.external_id=d.external_id AND k.uid=d.keep_uid
                    AND k.mode='authorized' AND k.published
                    JOIN calendar_events e ON e.external_id=d.external_id AND e.uid=d.duplicate_uid
                    AND e.mode='authorized' WHERE d.external_id=s.external_id
                )))
                ORDER BY last_synced_at NULLS FIRST,user_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """)
                )
            ).one_or_none()
            if not row:
                return None
            if row.pending_batch:
                return row, row.pending_batch
            args = dict(
                ext=row.external_id,
                portal=row.portal_since is not None,
                deadline=row.deadline_since is not None,
            )
            pending = await conn.execute(
                text("""
                SELECT uid,component,version FROM calendar_events e
                WHERE external_id=:ext AND mode='authorized' AND NOT published
                AND ((source='portal' AND :portal) OR (source='deadline' AND :deadline))
                AND NOT EXISTS (SELECT FROM calendar_portal_duplicates d
                    WHERE d.external_id=e.external_id AND d.duplicate_uid=e.uid)
                ORDER BY observed_at,uid LIMIT 100
            """),
                args,
            )
            changes = [upsert_change(r) for r in pending.mappings()]
            if not changes and row.portal_since:
                pairs = await conn.execute(
                    text("""
                    SELECT e.uid,e.version FROM calendar_portal_duplicates d
                    JOIN calendar_events k ON k.external_id=d.external_id AND k.uid=d.keep_uid
                    AND k.mode='authorized' AND k.published
                    JOIN calendar_events e ON e.external_id=d.external_id AND e.uid=d.duplicate_uid
                    AND e.mode='authorized' WHERE d.external_id=:ext ORDER BY e.uid LIMIT 100
                """),
                    args,
                )
                changes = [
                    dict(operation="delete", uid=str(r.uid), version=r.version + 1) for r in pairs
                ]
            if not changes:
                return None
            changes.sort(key=lambda c: c["uid"])
            await conn.execute(
                text("""
                UPDATE calendar_subscriptions SET pending_batch=CAST(:data AS jsonb)
                WHERE external_id=:ext
            """),
                dict(ext=row.external_id, data=json.dumps(changes)),
            )
            return row, changes

    async def publish(self) -> bool:
        item = await self.reserve()
        if not item:
            return False
        row, changes = item
        ext = row.external_id
        args = dict(ext=ext, data=json.dumps(changes))
        try:
            await self.client.batch(ext, changes)
        except CalendarError as exc:
            n = row.failures + 1
            delay = min(86400, max(15 * 2 ** min(n - 1, 4), exc.retry or 0))
            retry = timedelta(seconds=delay) if n < 5 and exc.status in (429, 502, 503) else None
            async with self.engine.begin() as conn:
                await conn.execute(
                    text("""
                    UPDATE calendar_subscriptions SET failures=:n,last_error=:error,
                        retry_at=now()+CAST(:retry AS interval)
                    WHERE external_id=:ext AND pending_batch=CAST(:data AS jsonb)
                """),
                    dict(**args, n=n, error=str(exc), retry=retry),
                )
            log.warning("calendar.batch_failed", error_type=str(exc))
            return True
        async with self.engine.begin() as conn:
            if not await conn.scalar(
                text("""
                UPDATE calendar_subscriptions SET pending_batch=NULL,last_synced_at=now(),
                    failures=0,last_error=NULL,retry_at=NULL
                WHERE external_id=:ext AND pending_batch=CAST(:data AS jsonb) AND NOT delete_pending
                RETURNING 1
            """),
                args,
            ):
                return True
            if changes[0]["operation"] == "upsert":
                await conn.execute(
                    text("""
                    UPDATE calendar_events e SET published=true
                    FROM jsonb_to_recordset(CAST(:data AS jsonb)) AS b(uid uuid,version bigint)
                    WHERE e.external_id=:ext AND e.mode='authorized'
                    AND e.uid=b.uid AND e.version=b.version
                """),
                    args,
                )
            else:
                for change in changes:
                    a = dict(ext=ext, uid=change["uid"], version=int(change["version"]) - 1)
                    if await conn.scalar(
                        text("""
                        DELETE FROM calendar_events WHERE external_id=:ext AND mode='authorized'
                        AND uid=:uid AND version=:version RETURNING 1
                    """),
                        a,
                    ):
                        await conn.execute(
                            text("""
                            UPDATE calendar_portal_aliases a SET event_uid=d.keep_uid
                            FROM calendar_portal_duplicates d WHERE d.external_id=:ext
                            AND a.external_id=:ext AND d.duplicate_uid=:uid AND a.event_uid=:uid
                        """),
                            a,
                        )
                    await conn.execute(
                        text("""
                        DELETE FROM calendar_portal_duplicates WHERE external_id=:ext AND duplicate_uid=:uid
                    """),
                        a,
                    )
        log.info("calendar.batch_accepted", count=len(changes))
        return True

    async def cleanup(self) -> bool:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    text("""
                SELECT * FROM caldera_cleanups WHERE retry_at<=now() ORDER BY retry_at LIMIT 1
            """)
                )
            ).one_or_none()
        if not row:
            return False
        ext = row.external_id
        delay = 60
        done = False
        requested = row.requested
        try:
            if row.action == "PAUSE":
                await self.client.pause(ext)
                done = True
            elif row.action == "DELETE":
                result = (
                    await self.client.request(ext, "GET", "sync/calendars/cleanup")
                    if requested
                    else {}
                )
                if not requested or result.get("failed_events") or result.get("last_error"):
                    result = await self.client.request(
                        ext, "DELETE", "sync/calendars", status=(200, 202)
                    )
                done = result.get("status") == "completed"
                requested = True
        except CalendarError as exc:
            delay = min(86400, max(exc.retry or 0, min(7200, 60 * 2 ** min(row.attempts, 7))))
            log.warning("calendar.cleanup_failed", error_type=str(exc))
        async with self.engine.begin() as conn:
            if done:
                await conn.execute(
                    text(
                        "DELETE FROM calendar_subscriptions WHERE external_id=:ext AND delete_pending"
                    ),
                    dict(ext=ext),
                )
                await conn.execute(
                    text("DELETE FROM caldera_cleanups WHERE external_id=:ext"), dict(ext=ext)
                )
            else:
                await conn.execute(
                    text("""
                    UPDATE caldera_cleanups SET requested=:requested,attempts=attempts+1,
                        retry_at=now()+CAST(:delay AS interval) WHERE external_id=:ext
                """),
                    dict(ext=ext, requested=requested, delay=timedelta(seconds=delay)),
                )
        return True

    async def run(self):
        wake = self.calendar.wake
        while True:
            wake.clear()
            try:
                for _ in range(4):
                    if not await self.cleanup():
                        break
                for _ in range(12):
                    if not await self.publish():
                        break
                else:
                    wake.set()
            except Exception as exc:
                log.error("calendar.sync_failed", error_type=type(exc).__name__)
            try:
                async with asyncio.timeout(15):
                    await wake.wait()
            except TimeoutError:
                pass
