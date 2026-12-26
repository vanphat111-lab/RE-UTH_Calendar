import asyncio
import gzip
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from curl_cffi.requests import Response

from uth_core.bootstrap.app import create_app
from uth_core.integrations.uth import moodle, moodle_transport
from uth_core.integrations.uth.moodle_transport import MoodleTransport
from uth_core.integrations.uth.transport import UthLogin
from uth_core.modules.sessions import Account, Credentials, Provider, SessionError
from uth_core.modules.users import Access


@asynccontextmanager
async def local_server(replies: list[tuple[int, str, bytes]]) -> AsyncIterator[tuple[str, list]]:
    calls = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            method, path, _ = (await reader.readline()).decode().split()
            headers = {}
            while line := (await reader.readline()).strip():
                key, value = line.decode().split(":", 1)
                headers[key.lower()] = value.strip()
            body = await reader.readexactly(int(headers.get("content-length", "0")))
            calls.append((method, path, headers, body))
            status, extra, content = replies.pop(0) if replies else (500, "", b"")
            writer.write(
                f"HTTP/1.1 {status} Test\r\n{extra}Content-Length: {len(content)}\r\nConnection: close\r\n\r\n".encode()
                + content
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(handle, "127.0.0.1", 0) as server:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}", calls


@pytest.mark.asyncio
async def test_libcurl_login_and_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = [
        (
            200,
            "Set-Cookie: MoodleSession=init; Path=/\r\nSet-Cookie: pref=vi; Path=/\r\n",
            b'<input name="logintoken" value="form">',
        ),
        (303, "Set-Cookie: MoodleSession=active; Path=/\r\nLocation: /my/\r\n", b""),
        (200, "", b"Dashboard"),
        (200, "Content-Encoding: gzip\r\n", gzip.compress(b'{"sesskey":"example"}')),
        (200, "", b"[{}]"),
        (403, "", b"denied"),
    ]
    async with local_server(replies) as (origin, calls), MoodleTransport(1) as pool:
        monkeypatch.setitem(moodle.ORIGINS, Provider.COURSE, origin)
        client = UthLogin(pool)
        session = await client.login(1, Provider.COURSE, Credentials("fixture", "a&b"))
        assert session.token == "example" and dict(session.cookies) == {
            "MoodleSession": "active",
            "pref": "vi",
        }
        assert parse_qs(calls[1][3].decode())["password"] == ["a&b"]
        assert calls[1][2]["content-type"] == "application/x-www-form-urlencoded"
        assert calls[2][:2] == ("GET", "/my/")
        assert "MoodleSession=active" in calls[2][2]["cookie"]
        async with client.connection(Provider.COURSE, operation="calendar.months") as http:
            http.cookies.update(dict(session.cookies))
            result = await http.post(
                "/lib/ajax/service.php", params={"sesskey": session.token}, json=[{}]
            )
            assert result.json() == [{}]
        assert calls[4][2]["content-type"] == "application/json"
        assert calls[4][1] == "/lib/ajax/service.php?sesskey=example"
        assert "MoodleSession=active" in calls[4][2]["cookie"]
        with pytest.raises(SessionError, match="UTH_ACCESS_DENIED"):
            await client.login(2, Provider.COURSE, Credentials("other", "fixture"))
        assert len(calls) == 6 and "cookie" not in calls[-1][2]


@pytest.mark.asyncio
async def test_challenge_cooldown_and_redirect(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from uth_core.infrastructure.logging import configure

    configure("INFO")
    replies = [
        (403, "cf-mitigated: challenge\r\nRetry-After: 90\r\n", b""),
        (302, "Location: http://127.0.0.1:1/other\r\n", b""),
    ]
    now = 10
    monkeypatch.setattr(moodle_transport, "monotonic", lambda: now)
    async with local_server(replies) as (origin, calls), MoodleTransport(1) as pool:
        monkeypatch.setitem(moodle.ORIGINS, Provider.THNN, origin)
        client = UthLogin(pool)
        for tick in (10, 75):
            now = tick
            with pytest.raises(SessionError, match="VERIFICATION_REQUIRED"):
                await client.login(1, Provider.THNN, Credentials("example", "fixture"))
        assert len(calls) == 1
        events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        (skipped,) = [e for e in events if e["event"] == "uth.request.skipped"]
        assert skipped["transport"] == "curl_cffi" and skipped["retry_after"] == 25
        now = 101
        with pytest.raises(SessionError, match="UTH_INVALID_REDIRECT"):
            await client.login(1, Provider.THNN, Credentials("example", "fixture"))
        assert len(calls) == 2


@pytest.mark.asyncio
async def test_curl_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    async def timeout(*args, **kwargs):
        raise moodle_transport.Timeout("private")

    monkeypatch.setattr(moodle_transport.AsyncSession, "request", timeout)
    async with MoodleTransport(1) as pool:
        with pytest.raises(httpx.TimeoutException, match="Moodle timeout"):
            await pool.handle_async_request(httpx.Request("GET", "https://example.invalid/"))


@pytest.mark.asyncio
async def test_course_thnn_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the production Core route with in-memory Course and THNN responses."""
    monkeypatch.setenv("CLIENT_TOKENS", '{"demo":"local"}')
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    revision = datetime.now(UTC)

    class DemoStore:
        async def consume(self, user):
            return Access(1, 0)

        async def status(self, uid):
            return revision

        async def load(self, uid, provider):
            return Account(revision, Credentials("fixture", "test"))

        async def accept(self, uid, version, session):
            assert version == revision

        async def revoke(self, uid, provider):
            assert provider == Provider.COURSE

        async def observe(self, uid, version, due):
            assert set(due) == {("course", "42"), ("thnn", "42")}
            return {("thnn", "42")}

    form = b'<form><input name="logintoken" value="form"></form>'

    logins = {"courses.ut.edu.vn": 0, "thnn.ut.edu.vn": 0}
    keys = []
    both_started = asyncio.Barrier(2)

    async def reply(self, method, url, *, headers, data, **kwargs):
        timeout = kwargs["timeout"]
        target = urlsplit(url)
        host = target.hostname
        is_course = host == "courses.ut.edu.vn"
        key = ("c" if is_course else "t") + str(logins[host])
        response = Response()
        response.status_code = 200
        if target.path == "/login/index.php":
            if method == "GET":
                assert timeout == 20 and "cookie" not in dict(headers)
                response.content = form
                logins[host] += 1
                if logins[host] == 1:
                    await asyncio.wait_for(both_started.wait(), 2)
            else:
                assert timeout == 25 and parse_qs(data.decode())["logintoken"] == ["form"]
                response.status_code = 303
                response.headers["Location"] = "/my/"
                response.headers["Set-Cookie"] = f"MoodleSession={key}; Path=/"
        else:
            assert dict(headers)["cookie"] == f"MoodleSession={key}"
            if target.path == "/my/":
                response.content = b"Dashboard"
            elif target.path == "/my/courses.php":
                assert timeout == 20
                response.content = json.dumps({"sesskey": key}).encode()
            else:
                assert method == "POST" and target.path == "/lib/ajax/service.php"
                assert target.query == f"sesskey={key}" and timeout == 15
                assert [i["args"]["month"] for i in json.loads(data)] == ["12", "1"]
                keys.append(key)
                if keys.count("c1") == 2 and key == "c1":
                    response.content = form
                else:
                    event = {
                        "id": 42,
                        "name": "Quiz" if is_course else "Lab",
                        "timesort": int(datetime(2027, 1, 1, tzinfo=UTC).timestamp()),
                    }
                    month = {"data": {"weeks": [{"days": [{"events": [event]}]}]}}
                    response.content = json.dumps([month, month]).encode()
        return response

    monkeypatch.setattr(moodle_transport.AsyncSession, "request", reply)
    app = create_app()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer local", "X-End-User-Id": "demo"},
        ) as http,
    ):
        store = DemoStore()
        app.state.users = app.state.sessions.store = store
        app.state.deadlines.accounts = app.state.deadlines.store = store
        for _ in range(2):
            response = await http.get("/v1/deadlines?start_date=2026-12-30&days=7")
            assert response.status_code == 200
            data = response.json()["data"]
            for source, title, completed in (("course", "Quiz", False), ("thnn", "Lab", True)):
                (item,) = data[source]["items"]
                assert item["title"] == title and item["completed"] is completed
                assert item["due_at"] == "2027-01-01T07:00:00+07:00"
        assert [k for k in keys if k.startswith("c")] == ["c1", "c1", "c2"]
        assert keys.count("t1") == 2
        assert logins == {"courses.ut.edu.vn": 2, "thnn.ut.edu.vn": 1}
