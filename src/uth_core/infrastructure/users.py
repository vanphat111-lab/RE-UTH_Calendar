import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.modules.spam import SpamState
from uth_core.modules.users import Access, Identity


class PostgresUsers:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def consume(self, user: Identity) -> Access:
        params = {"client": user.client_id, "external": user.external_id}
        async with self.engine.begin() as conn:
            # Upsert locks the row until both the counters and ban have been saved.
            row = (
                (
                    await conn.execute(
                        text("""
                INSERT INTO users (client_id, external_id)
                VALUES (:client, :external)
                ON CONFLICT (client_id, external_id)
                DO UPDATE SET updated_at = clock_timestamp()
                RETURNING id, spam_windows, spam_violations, banned_until,
                          ban_reason, last_violation_at, clock_timestamp() AS checked_at
            """),
                        params,
                    )
                )
                .mappings()
                .one()
            )
            state = SpamState(
                row["spam_windows"],
                row["spam_violations"],
                row["banned_until"],
                row["ban_reason"],
                row["last_violation_at"],
            )
            wait = state.consume(row["checked_at"])
            await conn.execute(
                text("""
                UPDATE users SET spam_windows=CAST(:windows AS jsonb),
                    spam_violations=:violations, banned_until=:until,
                    ban_reason=:reason, last_violation_at=:last
                WHERE id=:id
            """),
                {
                    "windows": json.dumps(state.windows),
                    "violations": state.violations,
                    "until": state.banned_until,
                    "reason": state.reason,
                    "last": state.last_violation_at,
                    "id": row["id"],
                },
            )
            return Access(row["id"], wait)
