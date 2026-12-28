from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from uth_core.modules.notifications import Preferences


class PostgresNotifications:
    def __init__(self, engine: AsyncEngine) -> None:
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
