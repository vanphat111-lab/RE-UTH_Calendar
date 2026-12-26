import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.sessions import Provider, SessionError
from uth_core.modules.users import Access, Identity

pytestmark = pytest.mark.asyncio
db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
PATH = "/v1/deadlines"
MARK = PATH + "/course/42"
HEADERS = {"Authorization": "Bearer first", "X-End-User-Id": "test"}
START = datetime(2090, 12, 30, tzinfo=SCHOOL_TZ)


def setup(monkeypatch: pytest.MonkeyPatch) -> None:
    if os.getenv("UTH_TEST_DB") != "1":
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first"}')
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())


class Fake:
    failed: Provider | None = None

    async def consume(self, user: Identity) -> Access:
        return Access(1, 0)

    async def status(self, uid: int) -> datetime:
        return START

    async def observe(self, uid, revision, due):
        return set()

    async def deadlines(self, uid, provider, start, days, *, revision):
        assert start.tzinfo == SCHOOL_TZ and days == 7
        if provider == self.failed:
            raise SessionError("UTH_TIMEOUT")
        return []


@pytest.mark.parametrize("failed", [Provider.THNN, Provider.COURSE])
async def test_source_failure_and_validation(
    monkeypatch: pytest.MonkeyPatch, failed: Provider
) -> None:
    setup(monkeypatch)
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        fake = Fake()
        fake.failed = failed
        app.state.users = fake
        service = app.state.deadlines
        service.accounts = service.store = service.calendar = fake
        assert (await http.get(PATH)).status_code == 401
        http.headers.update(HEADERS)
        response = await http.get(PATH)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data[failed] == {"status": "ERROR", "error": {"code": f"{failed.upper()}_TIMEOUT"}}
        other = "course" if failed == Provider.THNN else "thnn"
        assert data[other] == {"status": "SUCCESS", "items": []}
        for query in (
            "days=0",
            "days=367",
            "days=1.2",
            "start_date=2027-02-29",
            "start_date=9999-12-31",
            "start_date=20270101",
        ):
            assert (await http.get(PATH + "?" + query)).status_code == 422
        for body in ({"completed": 1}, {"completed": "true"}, {"completed": True, "due_at": None}):
            assert (await http.patch(MARK, json=body)).status_code == 422
        assert (await http.patch(PATH + "/portal/42", json={"completed": True})).status_code == 422
        service.calendar = None
        assert (await http.get(PATH)).json()["code"] == "UTH_NOT_CONFIGURED"


@db
async def test_deadlines_http_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    setup(monkeypatch)
    app = create_app()
    external = uuid4().hex
    calls = []
    stamp = START + timedelta(days=1)
    broken = False

    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        calls.append((host, req.url.path))
        if req.url.path == "/api/v1/user/login":
            return httpx.Response(
                200, json={"success": True, "token": "fixture.eyJleHAiOjQxMDI0NDQ4MDB9.example"}
            )
        if req.url.path == "/login/index.php":
            if req.method == "GET":
                return httpx.Response(
                    200,
                    text='<input name="logintoken" value="login">',
                    headers={"Set-Cookie": f"MoodleSession={host}; Path=/; Secure"},
                )
            return httpx.Response(303, headers={"Location": "/my/"})
        if req.url.path in ("/my/", "/my/courses.php"):
            return httpx.Response(200, text='{"sesskey":"private-key"}')
        assert req.url.path == "/lib/ajax/service.php"
        assert req.headers["cookie"] == f"MoodleSession={host}"
        assert req.url.params["sesskey"] == "private-key"
        payload = json.loads(req.content)
        assert [e["args"]["month"] for e in payload] == ["12", "1"]
        if broken and host == "thnn.ut.edu.vn":
            return httpx.Response(200, json=[{"error": True}] * 2)
        row = {
            "id": 42,
            "name": "Quiz",
            "timesort": int(stamp.timestamp()),
            "course": {"fullname": "Math"},
            "url": f"https://{host}/mod/quiz/view.php?id=3&sesskey=private-key",
        }
        return httpx.Response(200, json=[{"data": {"weeks": [{"days": [{"events": [row]}]}]}}] * 2)

    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={**HEADERS, "X-End-User-Id": external},
        ) as http,
    ):
        mock = httpx.MockTransport(handler)
        app.state.accounts.login.pool = mock
        app.state.accounts.login.moodle_pools = {Provider.COURSE: mock, Provider.THNN: mock}
        service = app.state.deadlines
        path = PATH + "?start_date=2090-12-30"
        assert (await http.get(path)).json()["code"] == "ACCOUNT_NOT_LINKED"
        assert (await http.patch(MARK, json={"completed": True})).status_code == 409
        assert (
            await http.put("/v1/account", json={"username": "001", "password": "example"})
        ).status_code == 200
        async with app.state.engine.connect() as conn:
            uid = await conn.scalar(
                text("SELECT id FROM users WHERE external_id=:id"), {"id": external}
            )

        async def stored():
            async with app.state.engine.connect() as conn:
                return (
                    await conn.execute(
                        text(
                            "SELECT * FROM completed_deadlines WHERE user_id=:uid ORDER BY source"
                        ),
                        {"uid": uid},
                    )
                ).all()

        response = await http.get(path)
        assert response.status_code == 200 and "private-key" not in response.text
        data = response.json()["data"]
        assert data["course"]["items"] == [
            {
                "id": "42",
                "title": "Quiz",
                "course_name": "Math",
                "due_at": stamp.isoformat(),
                "completed": False,
                "url": "https://courses.ut.edu.vn/mod/quiz/view.php?id=3",
            }
        ]
        assert not data["thnn"]["items"][0]["completed"]
        before = len(calls)
        assert (await http.patch(MARK, json={"completed": True})).json()["data"] == {
            "completed": True
        }
        (first,) = await stored()
        assert first.due_at is None and first.expires_at == first.completed_at + timedelta(days=90)
        assert (await http.patch(MARK, json={"completed": True})).status_code == 200
        assert (await stored())[0].completed_at == first.completed_at and len(calls) == before
        await service.read(uid, START, 7)
        assert (await stored())[0].expires_at == stamp + timedelta(days=7)
        stamp += timedelta(days=3)
        data = (await http.get(path)).json()["data"]
        assert data["course"]["items"][0]["completed"]
        assert not data["thnn"]["items"][0]["completed"]
        assert (await stored())[0].expires_at == stamp + timedelta(days=7)
        broken = True
        data = (await http.get(path)).json()["data"]
        assert data["thnn"]["error"]["code"] == "THNN_INVALID_DATA"
        assert data["course"]["status"] == "SUCCESS"
        assert sum(path == "/login/index.php" for _, path in calls) == 4
        assert (await http.patch(MARK, json={"completed": False})).status_code == 200
        assert (await http.patch(MARK, json={"completed": False})).status_code == 200
        assert await stored() == []
        await service.mark(uid, ("thnn", "unknown"), True)
        (unknown,) = await stored()
        assert unknown.due_at is None
        assert unknown.expires_at == unknown.completed_at + timedelta(days=90)
        await service.mark(uid, ("course", "42"), True)
        await service.read(uid, START, 7)
        await service.cleanup(unknown.expires_at - timedelta(seconds=1))
        assert len(await stored()) == 2
        await service.cleanup(unknown.expires_at)
        (remaining,) = await stored()
        assert remaining.source == "course"
        await service.cleanup(unknown.expires_at)
        assert await stored() == [remaining]

        # Same MSSV and Moodle event, distinct internal user and completion history.
        other = {"X-End-User-Id": uuid4().hex}
        assert (
            await http.put(
                "/v1/account", headers=other, json={"username": "001", "password": "example"}
            )
        ).status_code == 200
        assert (await http.patch(MARK, headers=other, json={"completed": True})).status_code == 200

        async def other_mark():
            async with app.state.engine.connect() as conn:
                return (
                    await conn.execute(
                        text("""
                    SELECT d.* FROM completed_deadlines d JOIN users u ON u.id=d.user_id
                    WHERE u.external_id=:id
                """),
                        {"id": other["X-End-User-Id"]},
                    )
                ).one_or_none()

        assert (await other_mark()).due_at is None
        broken = False
        data = (await http.get(path, headers=other)).json()["data"]
        assert data["course"]["items"][0]["completed"]
        assert (await other_mark()).due_at == stamp
        assert (await http.patch(MARK, headers=other, json={"completed": False})).status_code == 200
        assert await other_mark() is None
        assert await stored() == [remaining]
        revision = await app.state.accounts.status(uid)
        with pytest.raises(SessionError, match="ACCOUNT_CHANGED"):
            await service.store.observe(uid, revision - timedelta(seconds=1), {})
        with pytest.raises(ValueError):
            await service.cleanup(datetime.now(UTC).replace(tzinfo=None))
