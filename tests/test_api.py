from typing import Annotated

import pytest
from asgi_lifespan import LifespanManager
from fastapi import Depends, Request
from httpx import ASGITransport, AsyncClient

from uth_core.api.protocol import success
from uth_core.api.v1.dependencies import admin, client_id, identity
from uth_core.bootstrap.app import create_app
from uth_core.modules.users import Identity


@pytest.mark.asyncio
async def test_api(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CLIENT_TOKENS", '{"a":"test-secret","b":"test-second"}')
    monkeypatch.setenv("ADMIN_IDS", '{"a":["0042"]}')
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///test")
    app = create_app()

    @app.get("/test/client")
    async def service(client: Annotated[str, Depends(client_id)]) -> str:
        return client

    @app.get("/test/user")
    async def user(request: Request, who: Annotated[Identity, Depends(identity)]) -> dict:
        return success(request, who.external_id)

    @app.get("/test/admin")
    async def privileged(who: Annotated[Identity, Depends(admin)]) -> str:
        return who.client_id

    @app.get("/test/failure")
    async def error() -> None:
        raise RuntimeError("test-secret")

    async with (
        LifespanManager(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        response = await http.get("/test/user")
        assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
        assert response.headers["content-type"] == "application/problem+json"
        http.headers["Authorization"] = "Bearer test-secret"
        assert (await http.get("/test/client")).json() == "a"
        assert (await http.get("/test/user")).status_code == 422
        http.headers["X-End-User-Id"] = "0042"
        trace = "a" * 32
        http.headers["traceparent"] = f"00-{trace}-1111111111111111-01"
        res = await http.get("/test/user")
        assert res.json() == {"data": "0042", "meta": {"trace_id": trace}}
        assert res.headers["x-trace-id"] == trace
        assert (await http.get("/test/admin")).status_code == 200
        http.headers["Authorization"] = "Bearer test-second"
        assert (await http.get("/test/admin")).status_code == 403
        failed = await http.get("/test/failure?password=test-secret")
        assert failed.status_code == 500 and failed.json()["trace_id"] == trace
        assert "test-secret" not in failed.text + capsys.readouterr().out
