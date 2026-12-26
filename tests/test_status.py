import asyncio
import json
from functools import partial

import httpx
import pytest
from asgi_lifespan import LifespanManager

from uth_core.application.status import Status
from uth_core.bootstrap.app import create_app
from uth_core.integrations.uth.status import reachable
from uth_core.modules.sessions import Provider


@pytest.mark.asyncio
async def test_independent_probes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first"}')
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers and "cookie" not in request.headers
        calls.append(request.url.host)
        if request.url.host == "courses.ut.edu.vn":
            raise httpx.ConnectError("offline")
        if request.url.host == "thnn.ut.edu.vn":
            return httpx.Response(200)
        assert request.headers["user-agent"] == "okhttp/4.12.0"
        return httpx.Response(401)

    async def unavailable() -> bool:
        return False

    app = create_app()
    pool = httpx.MockTransport(handler)
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        app.state.status = Status(
            portal=partial(reachable, pool, Provider.PORTAL),
            course=partial(reachable, pool, Provider.COURSE),
            thnn=partial(reachable, pool, Provider.THNN),
            database=unavailable,
        )
        path = "/v1/system/status"
        assert (await http.get(path)).status_code == 401
        http.headers["Authorization"] = "Bearer first"
        assert (await http.get(path)).status_code == 422
        http.headers["X-End-User-Id"] = "example"
        responses = await asyncio.gather(*(http.get(path) for _ in range(4)))
        assert len(calls) == 3
        output = capsys.readouterr().out
        assert "offline" not in output
        events = [json.loads(line) for line in output.splitlines()]
        probes = {e["provider"]: e for e in events if e.get("operation") == "status"}
        assert probes["course"]["event"] == "uth.request.failed"
        assert probes["course"]["error_type"] == "ConnectError"
        assert probes["portal"]["event"] == "uth.request.completed"
        assert probes["portal"]["upstream_status"] == 401
        assert probes["thnn"]["upstream_status"] == 200
        for response in responses:
            data = response.json()["data"]
            assert data["portal"]["status"] == data["thnn"]["status"] == "AVAILABLE"
            assert data["course"]["status"] == data["database"]["status"] == "UNAVAILABLE"
            assert all(entry["latency_ms"] >= 0 for entry in data.values())
