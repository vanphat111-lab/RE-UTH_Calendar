from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from uth_core.modules.sessions import SessionError


async def remove_user(
    conn: AsyncConnection, user_id: int, reason: str, *, pause_calendar: bool = True
):
    """Caller holds the users row lock. An existing explicit DELETE takes precedence."""
    params = {"uid": user_id}
    ext = await conn.scalar(
        text("SELECT external_id FROM calendar_subscriptions WHERE user_id=:uid FOR UPDATE"), params
    )
    if ext:
        if not pause_calendar:
            raise SessionError("CALENDAR_LINKED")
        # Preserve a previously confirmed full cleanup. A replacement alone only pauses.
        await conn.execute(
            text("""
            INSERT INTO caldera_cleanups(external_id,action) VALUES (:ext,'PAUSE')
            ON CONFLICT(external_id) DO NOTHING
        """),
            dict(ext=ext),
        )
    await conn.execute(
        text("""
        DELETE FROM notification_deliveries d USING users u
        WHERE u.id=:uid AND d.client_id=u.client_id AND d.recipient_id=u.external_id
    """),
        params,
    )
    await conn.execute(
        text("""
        INSERT INTO user_deletion_logs(subject_ref,reason)
        VALUES (CAST(CAST(:uid AS bigint) AS text),:reason)
    """),
        dict(**params, reason=reason),
    )
    # DELETE cascades to the old account, sessions, settings, deadlines and jobs.
    return (
        (
            await conn.execute(
                text("""
        DELETE FROM users WHERE id=:uid
        RETURNING client_id,external_id,banned_until,ban_reason,spam_violations,
                  last_violation_at,spam_windows::text AS windows
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
