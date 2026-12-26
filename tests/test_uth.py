import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from uth_core.integrations.uth.portal import USER_AGENT, token_expiry
from uth_core.integrations.uth.transport import UthLogin, retry_seconds
from uth_core.modules.sessions import Credentials, Provider, RateLimited, SessionError

FIXTURES = Path(__file__).parent / "fixtures/uth"
CREDS = Credentials("example", "private-value")


@pytest.mark.asyncio
async def test_portal_session() -> None:
    def login(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/user/login"
        assert request.method == "POST"
        assert request.headers["user-agent"] == USER_AGENT
        assert json.loads(request.content) == {
            "username": "UserA",
            "password": "private-value",
            "deviceId": "e37dfda6-8bc3-5435-bc31-0ac95e8db7dd",
            "deviceModel": "2412DPC0AG",
            "deviceName": "onyx",
            "deviceVersion": "15",
            "platform": "Android",
            "versionApp": "2.0.26",
            "lang": "vi",
            "lat": 0.0,
            "long": 0.0,
            "fcmToken": "",
        }
        return httpx.Response(200, json=json.loads((FIXTURES / "portal.json").read_text()))

    session = await UthLogin(httpx.MockTransport(login)).login(
        1, Provider.PORTAL, Credentials("UserA", CREDS.password, "0042")
    )
    assert session.expires_at == datetime(2100, 1, 1, tzinfo=UTC)
    assert session.token not in repr(session)
    assert CREDS.password not in repr(CREDS)


@pytest.mark.parametrize("token", ["not-a-jwt", "a.e30.b", "a.eyJleHAiOjF9.b", "a.!!!!.b"])
def test_invalid_or_expired(token: str) -> None:
    with pytest.raises(SessionError, match="INVALID_PORTAL_TOKEN"):
        token_expiry(token)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (200, {"success": True}, "OTP_REQUIRED"),
        (403, {}, "UTH_ACCESS_DENIED"),
        (400, {"message": "Sai mật khẩu"}, "INVALID_CREDENTIALS"),
        (200, [], "INVALID_PORTAL_RESPONSE"),
        (503, {}, "UTH_UNAVAILABLE"),
    ],
)
async def test_portal_errors(status: int, body: object, reason: str) -> None:
    client = UthLogin(httpx.MockTransport(lambda _: httpx.Response(status, json=body)))
    with pytest.raises(SessionError, match=reason):
        await client.login(1, Provider.PORTAL, CREDS)


@pytest.mark.asyncio
async def test_moodle_cookie_isolation() -> None:
    count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal count
        if request.url.path == "/login/index.php" and request.method == "GET":
            assert "cookie" not in request.headers
            count += 1
            return httpx.Response(
                200,
                text=(FIXTURES / "login.html").read_text(),
                headers={"Set-Cookie": f"MoodleSession={count}; Path=/; Secure; Max-Age=90"},
            )
        if request.method == "POST":
            fields = parse_qs(request.content.decode())
            assert fields["logintoken"] == ["example-form"]
            return httpx.Response(303, headers={"Location": "/my/"})
        return httpx.Response(200, text=(FIXTURES / "courses.html").read_text())

    client = UthLogin(httpx.MockTransport(handler))
    sessions = await asyncio.gather(
        *(
            client.login(i, p, CREDS)
            for i, p in enumerate([Provider.COURSE, Provider.THNN, Provider.COURSE])
        )
    )
    assert len({s.cookies for s in sessions}) == 3
    assert all(
        s.token == "example-session"
        and s.valid()
        and s.expires_at <= datetime.now(UTC) + timedelta(seconds=90)
        for s in sessions
    )


@pytest.mark.asyncio
async def test_no_external_redirect() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "courses.ut.edu.vn"
        return httpx.Response(307, headers={"Location": "https://example.org/"})

    with pytest.raises(SessionError, match="UTH_INVALID_REDIRECT"):
        await UthLogin(httpx.MockTransport(handler)).login(1, Provider.COURSE, CREDS)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 200])
async def test_rate_limit(status: int) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, json={"status": 429}, headers={"Retry-After": "30"})

    client = UthLogin(httpx.MockTransport(handler))
    for _ in range(2):
        with pytest.raises(RateLimited) as err:
            await client.login(1, Provider.PORTAL, CREDS)
        assert 0 < err.value.retry_after <= 30
    assert calls == 1
    assert retry_seconds(None) == 300
    assert retry_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 1


@pytest.mark.asyncio
async def test_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private-value")

    client = UthLogin(httpx.MockTransport(handler))
    with pytest.raises(SessionError, match="^UTH_TIMEOUT$"):
        await client.login(1, Provider.COURSE, CREDS)
    with pytest.raises(RateLimited):
        await client.login(1, Provider.COURSE, CREDS)


@pytest.mark.asyncio
async def test_provider_concurrency_and_independent_cooldown() -> None:
    running = peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal running, peak
        if request.url.host == "courses.ut.edu.vn":
            return httpx.Response(429, headers={"Retry-After": "60"})
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1
        return httpx.Response(200, json=json.loads((FIXTURES / "portal.json").read_text()))

    client = UthLogin(httpx.MockTransport(handler), concurrency=2)
    with pytest.raises(RateLimited):
        await client.login(1, Provider.COURSE, CREDS)
    await asyncio.gather(*(client.login(i, Provider.PORTAL, CREDS) for i in range(8)))
    assert peak == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("challenge", [True, False])
async def test_forbidden_login_diagnostics(
    challenge: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    from uth_core.infrastructure.logging import configure

    configure("INFO")
    headers = {"cf-mitigated": "challenge"} if challenge else {}
    client = UthLogin(
        httpx.MockTransport(lambda _: httpx.Response(403, headers=headers, text="private-response"))
    )
    code = "VERIFICATION_REQUIRED" if challenge else "UTH_ACCESS_DENIED"
    with pytest.raises(SessionError, match=code):
        await client.login(1, Provider.PORTAL, CREDS)
    output = capsys.readouterr().out
    assert "private-response" not in output and CREDS.password not in output
    failed, event, login = [json.loads(line) for line in output.splitlines()]
    assert failed["event"] == "uth.request.failed" and failed["upstream_status"] == 403
    assert event["event"] == "uth.access.denied"
    assert login["event"] == "uth.login.failed"
    assert event["challenge"] is challenge and event["upstream_status"] == 403
    assert event["operation"] == "login" and event["provider"] == "portal"
