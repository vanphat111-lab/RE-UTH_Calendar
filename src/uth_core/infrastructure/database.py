import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def create_database(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


async def ready(engine: AsyncEngine, deadline_seconds: float) -> bool:
    try:
        async with asyncio.timeout(deadline_seconds), engine.connect() as connection:
            await connection.execute(
                text(
                    "SELECT u.spam_windows,d.last_result FROM users u CROSS JOIN notification_deliveries d WHERE false"
                )
            )
    except Exception:
        # Driver errors can include credentials. Expose only availability.
        return False
    return True
