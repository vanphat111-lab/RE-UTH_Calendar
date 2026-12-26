import json
import os
from typing import Literal

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import event

from uth_core.bootstrap.app import create_app
from uth_core.bootstrap.settings import Settings
from uth_core.infrastructure.logging import safe_fields


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_health_and_shutdown(
    level: Literal["INFO", "DEBUG"], capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(
        Settings(
            log_level=level,
            database_url=SecretStr("postgresql+asyncpg:///missing?host=/nonexistent"),
        )
    )
    disposed = []
    async with LifespanManager(app):
        event.listen(
            app.state.engine.sync_engine, "engine_disposed", lambda engine: disposed.append(True)
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/readyz")).status_code == 503
            assert (await client.get("/healthz")).status_code == 200
    logs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert logs[0]["route"] == "/readyz" and logs[0]["level"] == "info"
    if level == "INFO":
        assert len(logs) == 1
    else:
        assert logs[1]["route"] == "/healthz" and logs[1]["level"] == "debug"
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
