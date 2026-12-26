from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from uth_core.modules.deadlines import Key
from uth_core.modules.sessions import SessionError


async def _linked(conn: AsyncConnection, uid: int) -> datetime:
    # Serialize with account replacement and concurrent GET/PATCH for this user.
    params = {"uid": uid}
    if not await conn.scalar(text("SELECT id FROM users WHERE id=:uid FOR UPDATE"), params):
        raise SessionError("ACCOUNT_CHANGED")
    revision = await conn.scalar(
        text("SELECT updated_at FROM school_accounts WHERE user_id=:uid"), params
    )
    if revision is None:
        raise SessionError("ACCOUNT_NOT_LINKED")
    return revision


class PostgresCompletions:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def observe(self, uid: int, revision: datetime, due: dict[Key, datetime]) -> set[Key]:
        async with self.engine.begin() as conn:
            if await _linked(conn, uid) != revision:
                raise SessionError("ACCOUNT_CHANGED")
            if not due:
                return set()
            params = {
                "uid": uid,
                "sources": [k[0] for k in due],
                "ids": [k[1] for k in due],
                "dates": list(due.values()),
            }
            rows = await conn.execute(
                text("""
                WITH observed AS (
                    SELECT * FROM unnest(CAST(:sources AS text[]), CAST(:ids AS text[]),
                                         CAST(:dates AS timestamptz[])) AS o(source, external_id, due)
                ), marked AS (
                    SELECT d.source,d.external_id,d.due_at,o.due
                    FROM completed_deadlines d JOIN observed o USING(source,external_id)
                    WHERE d.user_id=:uid FOR UPDATE OF d
                ), extended AS (
                    UPDATE completed_deadlines d
                    SET due_at=m.due, expires_at=greatest(m.due,d.completed_at)+interval '168 hours'
                    FROM marked m WHERE d.user_id=:uid AND d.source=m.source
                    AND d.external_id=m.external_id AND (m.due_at IS NULL OR m.due>m.due_at)
                )
                SELECT source,external_id FROM marked
            """),
                params,
            )
            return {(r.source, r.external_id) for r in rows}

    async def mark(self, uid: int, key: Key, completed: bool, due: datetime | None) -> None:
        async with self.engine.begin() as conn:
            await _linked(conn, uid)
            params = {"uid": uid, "source": key[0], "id": key[1]}
            if not completed:
                await conn.execute(
                    text("""
                    DELETE FROM completed_deadlines
                    WHERE user_id=:uid AND source=:source AND external_id=:id
                """),
                    params,
                )
                return
            await conn.execute(
                text("""
                INSERT INTO completed_deadlines(user_id,source,external_id,due_at,expires_at)
                VALUES (:uid,:source,:id,:due,
                    CASE WHEN CAST(:due AS timestamptz) IS NULL THEN now()+interval '2160 hours'
                    ELSE greatest(:due,now())+interval '168 hours' END)
                ON CONFLICT (user_id,source,external_id) DO NOTHING
            """),
                {**params, "due": due},
            )

    async def cleanup(self, now: datetime) -> int:
        async with self.engine.begin() as conn:
            result = await conn.execute(
                text("""
                DELETE FROM completed_deadlines WHERE expires_at<=:now
                AND source IN ('course','thnn')
            """),
                {"now": now},
            )
            return result.rowcount
