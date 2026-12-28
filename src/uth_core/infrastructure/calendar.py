from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.application.calendar import sources
from uth_core.infrastructure.calendar_events import observe
from uth_core.integrations.caldera import CalendarError


class PostgresCalendar:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def subscription(self, uid: int, *, create=False, changes=None, sync=False, delete=False):
        async with self.engine.begin() as conn:
            args = {"uid": uid}
            if not await conn.scalar(
                text("""
                SELECT u.id FROM users u JOIN school_accounts a ON a.user_id=u.id
                WHERE u.id=:uid FOR UPDATE OF u
            """),
                args,
            ):
                raise CalendarError("ACCOUNT_NOT_LINKED", 409)
            if create or changes and any(changes.values()):
                await conn.execute(
                    text("""
                        INSERT INTO calendar_subscriptions(user_id,external_id) VALUES (:uid,:ext)
                        ON CONFLICT(user_id) DO NOTHING
                    """),
                    dict(uid=uid, ext=uuid4()),
                )
            row = (
                (
                    await conn.execute(
                        text("""
                SELECT * FROM calendar_subscriptions WHERE user_id=:uid FOR UPDATE
            """),
                        args,
                    )
                )
                .mappings()
                .one_or_none()
            )
            flags = sources(row)
            if sync and not any(flags.values()):
                raise CalendarError("SOURCE_DISABLED", 409)
            if not row:
                return None
            if delete:
                if not row["delete_pending"]:
                    await conn.execute(
                        text("""
                        UPDATE calendar_subscriptions SET portal_since=NULL,deadline_since=NULL,
                            delete_pending=true,pending_batch=NULL WHERE user_id=:uid
                    """),
                        args,
                    )
                    await conn.execute(
                        text("""
                        INSERT INTO caldera_cleanups(external_id) VALUES (:ext) ON CONFLICT DO NOTHING
                    """),
                        {"ext": row["external_id"]},
                    )
                    await conn.execute(
                        text("DELETE FROM calendar_scan_jobs WHERE external_id=:ext"),
                        {"ext": row["external_id"]},
                    )
            elif changes or sync:
                if row["delete_pending"]:
                    raise CalendarError("CLEANUP_PENDING", 409)
                if changes and all(flags[key] == value for key, value in changes.items()):
                    return row
                for name, on in (flags if sync else (changes or {})).items():
                    if not sync and flags[name] == on:
                        continue
                    if not sync:
                        # Only the two application-defined column names can reach this query.
                        column = {"portal": "portal_since", "deadline": "deadline_since"}[name]
                        await conn.execute(
                            text(f"""
                            UPDATE calendar_subscriptions SET {column}=CASE WHEN :enabled THEN now() END,
                                pending_batch=CASE WHEN :enabled THEN pending_batch END
                            WHERE user_id=:uid
                        """),
                            dict(uid=uid, enabled=on),
                        )
                    for code in ["portal"] if name == "portal" else ["course", "thnn"]:
                        if on:
                            await conn.execute(
                                text("""
                                INSERT INTO calendar_scan_jobs(external_id,source,requested_at)
                                VALUES (:ext,:code,clock_timestamp())
                                ON CONFLICT (external_id,source) DO UPDATE
                                SET due_at=now(),requested_at=EXCLUDED.requested_at
                            """),
                                dict(ext=row["external_id"], code=code),
                            )
                        else:
                            await conn.execute(
                                text("""
                                DELETE FROM calendar_scan_jobs WHERE external_id=:ext AND source=:code
                            """),
                                dict(ext=row["external_id"], code=code),
                            )
                row = (
                    (
                        await conn.execute(
                            text("""
                    UPDATE calendar_subscriptions SET caldera_enabled=true,last_error=NULL,
                        failures=0,retry_at=NULL WHERE user_id=:uid RETURNING *
                """),
                            args,
                        )
                    )
                    .mappings()
                    .one()
                )
        return row

    async def observe(self, uid, scope, periods, rows, stamp):
        return await observe(self.engine, uid, scope, periods, rows, stamp)
