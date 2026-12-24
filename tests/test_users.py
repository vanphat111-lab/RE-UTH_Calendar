import asyncio
import os
from typing import Annotated
from uuid import uuid4

import pytest
from asgi_lifespan import LifespanManager
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from uth_core.api.v1.dependencies import active_user
from uth_core.bootstrap.app import create_app
from uth_core.modules.users import Identity

pytestmark = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")


@pytest.mark.asyncio
async def test_concurrent_users_and_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIENT_TOKENS", '{"first":"one","second":"two"}')
    subject = uuid4().hex
    headers = {"Authorization": "Bearer one", "X-End-User-Id": subject}
    app = create_app()

    @app.get("/test/access")
    async def access(user_id: Annotated[int, Depends(active_user)]) -> int:
        return user_id

    async with (
        LifespanManager(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        responses = await asyncio.gather(
            *(http.get("/test/access", headers=headers) for _ in range(11))
        )
        allowed = [r.json() for r in responses if r.status_code == 200]
        assert len(allowed) == 10 and len(set(allowed)) == 1
        denied = next(r for r in responses if r.status_code == 429)
        assert denied.json()["code"] == "RATE_LIMITED"
        assert denied.headers["retry-after"] == "120"
        other = await http.get("/test/access", headers={**headers, "Authorization": "Bearer two"})
        assert other.status_code == 200 and other.json() != allowed[0]

    restarted = create_app()
    async with LifespanManager(restarted):
        user = Identity("first", subject)
        assert (await restarted.state.users.consume(user)).retry_after > 0
        async with restarted.state.engine.begin() as conn:
            assert not await conn.scalar(
                text("SELECT EXISTS(SELECT FROM user_retention WHERE user_id=:id)"),
                {"id": allowed[0]},
            )
            await conn.execute(
                text(
                    "UPDATE users SET banned_until=now()-interval '1 second', spam_windows='{}' WHERE id=:id"
                ),
                {"id": allowed[0]},
            )
        assert (await restarted.state.users.consume(user)).retry_after == 0
