from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from uth_core.api import health, protocol
from uth_core.bootstrap.settings import Settings
from uth_core.infrastructure import database, logging
from uth_core.infrastructure.users import PostgresUsers


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()  # pyright: ignore[reportCallIssue] - reads DATABASE_URL from env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.configure(config.log_level)
        engine = database.create_database(config.database_url.get_secret_value())
        app.state.engine = engine
        app.state.users = PostgresUsers(engine)
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
                app.state.http = http
                yield
        finally:
            await engine.dispose()

    app = FastAPI(title="uthCalendar Core", version="1.0.0", lifespan=lifespan, redoc_url=None)
    app.state.settings = config
    protocol.install(app)
    app.include_router(health.router)
    return app
