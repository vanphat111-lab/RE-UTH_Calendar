import os

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import event

from uth_core.bootstrap.app import create_app
from uth_core.bootstrap.settings import Settings
from uth_core.infrastructure.logging import safe_fields


@pytest.mark.asyncio
async def test_health_and_shutdown() -> None:
    app = create_app(
        Settings(database_url=SecretStr("postgresql+asyncpg:///missing?host=/nonexistent"))
    )
    disposed = []
    async with LifespanManager(app):
        event.listen(
            app.state.engine.sync_engine, "engine_disposed", lambda engine: disposed.append(True)
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/readyz")).status_code == 503
            assert (await client.get("/healthz")).status_code == 200
    assert app.state.http.is_closed
    assert disposed == [True]


def test_log_filter() -> None:
    assert safe_fields(
        None,
        "info",
        {"event": "ok", "password": "secret", "headers": {"token": "abc"}, "error": "secret"},
    ) == {"event": "ok"}


@pytest.mark.skipif(not os.getenv("UTH_TEST_DB"), reason="make test-db")
@pytest.mark.asyncio
async def test_ready() -> None:
    app = create_app()
    async with (
        LifespanManager(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/readyz")).status_code == 200
