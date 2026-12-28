import json
from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.modules.calendar_events import (
    deadline_event,
    map_observation,
    portal_observation,
    resolve_portal_events,
)
from uth_core.modules.calendar_scan import month_days, moodle_rows


async def portal(conn: AsyncConnection, ext, rows, stamp, day):
    ids = set()
    observations = []
    for row in rows:
        item = portal_observation(str(ext), row, expected_day=day)
        if item:
            observations.append(item)
            ids.update(uid for uid in (item.id_uid, item.slot_uid) if uid)
    if not ids:
        return {}
    args = dict(ext=ext, ids=list(ids))
    refs = await conn.execute(
        text("""
        SELECT a.alias_uid,a.event_uid FROM calendar_portal_aliases a
        JOIN calendar_events e ON e.external_id=a.external_id AND e.uid=a.event_uid
        WHERE a.external_id=:ext AND e.mode='authorized' AND a.alias_uid=ANY(CAST(:ids AS uuid[]))
    """),
        args,
    )
    aliases = {str(r.alias_uid): str(r.event_uid) for r in refs}
    args["ids"] = list(ids.union(aliases.values()))
    prior = await conn.execute(
        text("""
        SELECT uid,component,observed_at FROM calendar_events WHERE external_id=:ext
        AND mode='authorized' AND source='portal' AND uid=ANY(CAST(:ids AS uuid[]))
    """),
        args,
    )
    stored = {str(r["uid"]): r for r in prior.mappings()}
    events, updates, duplicates = resolve_portal_events(
        str(ext), observations, stamp, aliases, stored
    )
    aliases_to_store = [
        dict(ext=ext, uid=uid, alias=alias, slot=is_slot, stamp=stamp)
        for _, alias, uid, is_slot, _ in updates
    ]
    slots = [a for a in aliases_to_store if a["slot"]]
    if slots:
        await conn.execute(
            text("""
            DELETE FROM calendar_portal_aliases WHERE external_id=:ext AND event_uid=:uid
            AND is_slot AND alias_uid<>:alias AND observed_at<=:stamp
        """),
            slots,
        )
    if aliases_to_store:
        await conn.execute(
            text("""
            INSERT INTO calendar_portal_aliases AS a
                (external_id,alias_uid,event_uid,is_slot,observed_at)
            VALUES (:ext,:alias,:uid,:slot,:stamp)
            ON CONFLICT (external_id,alias_uid) DO UPDATE SET observed_at=EXCLUDED.observed_at
            WHERE a.event_uid=EXCLUDED.event_uid AND a.observed_at<EXCLUDED.observed_at
        """),
            aliases_to_store,
        )
    for _, duplicate, keep in duplicates:
        await conn.execute(
            text("""
            INSERT INTO calendar_portal_duplicates VALUES (:ext,:duplicate,:keep) ON CONFLICT DO NOTHING
        """),
            dict(ext=ext, duplicate=duplicate, keep=keep),
        )
    return events


async def observe(
    engine: AsyncEngine,
    uid: int,
    scope: str,
    periods: list[date],
    rows: list[dict],
    stamp: datetime,
) -> bool:
    source = "portal" if scope.startswith("portal_") else "deadline"
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL lock_timeout='250ms'"))
        ext = await conn.scalar(
            text("""
            SELECT external_id FROM calendar_subscriptions WHERE user_id=:user AND NOT delete_pending
            AND caldera_enabled AND (CASE WHEN :portal THEN portal_since ELSE deadline_since END)<=:stamp
            FOR UPDATE
        """),
            dict(user=uid, portal=source == "portal", stamp=stamp),
        )
        if not ext:
            return False
        coverage = {}
        if scope == "portal_month":
            days = month_days(rows, periods[0])
            coverage[periods[0]] = {"days": [d.isoformat() for d in sorted(days)]}
            events = {}
        elif source == "portal":
            day = periods[0] if scope == "portal_day" else None
            if day is None:
                rows = [r for r in rows if in_week(r, periods[0])]
            events = await portal(conn, ext, rows, stamp, day)
            if day and len(events) == len(rows):
                coverage[day] = {}
        else:
            if periods:
                rows, coverage = moodle_rows(periods, rows, stamp)
            events = map_observation(str(ext), rows, lambda key, r: deadline_event(key, r, scope))
            if len(events) != len(rows):
                coverage = {}
        if events:
            await conn.execute(
                text("""
                INSERT INTO calendar_events AS e
                    (external_id,source,mode,uid,component,observed_at)
                VALUES (:ext,:source,'authorized',:uid,CAST(:data AS jsonb),:stamp)
                ON CONFLICT (external_id,mode,uid) DO UPDATE SET
                    observed_at=EXCLUDED.observed_at,component=EXCLUDED.component,
                    version=CASE WHEN e.component-'timesort'=EXCLUDED.component-'timesort'
                        THEN e.version ELSE greatest(e.version+2,EXCLUDED.version) END,
                    published=e.published AND e.component-'timesort'=EXCLUDED.component-'timesort'
                WHERE e.observed_at<EXCLUDED.observed_at
            """),
                [
                    dict(ext=ext, source=source, uid=k, data=json.dumps(v), stamp=stamp)
                    for k, v in events.items()
                ],
            )
        if coverage:
            await conn.execute(
                text("""
                INSERT INTO calendar_scan_coverage AS c (external_id,scope,period,observed_at,details)
                VALUES (:ext,:scope,:day,:stamp,CAST(:details AS jsonb))
                ON CONFLICT (external_id,scope,period) DO UPDATE SET
                    observed_at=EXCLUDED.observed_at,details=EXCLUDED.details
                WHERE c.observed_at<EXCLUDED.observed_at
            """),
                [
                    dict(ext=ext, scope=scope, day=k, stamp=stamp, details=json.dumps(v))
                    for k, v in coverage.items()
                ],
            )
        return bool(events)


def in_week(row: dict, monday: date) -> bool:
    try:
        day = datetime.strptime(row["ngayBatDauHoc"], "%d/%m/%Y").date()
        return monday <= day < monday + timedelta(days=7)
    except (ValueError, KeyError, TypeError):
        return False
