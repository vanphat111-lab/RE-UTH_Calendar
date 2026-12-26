import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from uuid import uuid5

import httpx
import pytest

from uth_core.integrations.uth.calendar import Scope, UthCalendar
from uth_core.integrations.uth.portal import DEVICE_NAMESPACE, USER_AGENT
from uth_core.integrations.uth.transport import UthLogin
from uth_core.modules.sessions import (
    Account,
    Credentials,
    Provider,
    Session,
    SessionError,
    Sessions,
)

DAY = date(2026, 12, 9)
PORTAL = Provider.PORTAL


class Store:
    def __init__(self) -> None:
        self.revoked = 0
        self.portal: Session | None = None
        self.revision = datetime.now(UTC)

    async def load(self, user_id: int, provider: Provider) -> Account:
        return Account(
            self.revision,
            Credentials("UserA", "private", "0042"),
            self.portal if provider == PORTAL else None,
        )

    async def accept(self, user_id: int, revision: datetime, session: Session) -> None:
        if session.provider == PORTAL:
            self.portal = session

    async def revoke(self, user_id: int, provider: Provider) -> None:
        self.revoked += 1
        self.portal = None


class Login:
    def __init__(self) -> None:
        self.count = 0

    async def login(self, user_id: int, provider: Provider, credentials: Credentials) -> Session:
        self.count += 1
        return Session(
            provider,
            f"token{self.count}",
            datetime.now(UTC) + timedelta(hours=1),
            (("MoodleSession", "fixture"),),
        )


def reader(handler: Callable[[httpx.Request], httpx.Response]) -> tuple[UthCalendar, Login, Store]:
    login = Login()
    store = Store()
    return UthCalendar(Sessions(store, login), UthLogin(httpx.MockTransport(handler))), login, store


@pytest.mark.asyncio
async def test_schedule_queries_and_fallback() -> None:
    queries = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["user-agent"] == USER_AGENT
        assert request.headers["Authorization"] == "Bearer token1"
        queries.append((request.url.path, request.url.params["date"]))
        a = {"maLopHocPhan": "A", "tuTiet": 1, "denTiet": 3, "ngayBatDauHoc": "07/12/2026"}
        b = {**a, "maLopHocPhan": "B"}
        body = (
            [a, b]
            if request.url.path.endswith("tuan")
            else [{**a, "tuGio": "06:45:00"}, {**b, "tuGio": "13:00"}, {**b, "tuGio": "13:30"}]
        )
        return httpx.Response(200, json={"success": True, "body": body})

    api, _, _ = reader(handler)
    first, second = await api.week(1, DAY)
    assert first["tuGio"] == "06:45" and "tuGio" not in second
    await api.schedule(1, DAY, Scope.MONTH)
    assert queries == [
        ("/api/v1/lichhoc/tuan", "2026-12-07"),
        ("/api/v1/lichhoc/ngay", "2026-12-07"),
        ("/api/v1/lichhoc/thang", "2026-12-01"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("again", [True, False])
async def test_refresh_once(again: bool, capsys: pytest.CaptureFixture[str]) -> None:
    from uth_core.infrastructure.logging import configure

    configure("INFO")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] == "Bearer token1" or again:
            return httpx.Response(401)
        return httpx.Response(200, json={"success": True, "body": []})

    api, login, store = reader(handler)
    if again:
        with pytest.raises(SessionError, match="SESSION_REJECTED"):
            await api.schedule(1, DAY)
    else:
        assert await api.schedule(1, DAY) == []
    assert login.count == 2 and store.revoked == (2 if again else 1)
    output = capsys.readouterr().out
    assert "token1" not in output and "token2" not in output
    events = [json.loads(line)["event"] for line in output.splitlines()]
    assert events.count("uth.request.retry") == events.count("uth.session.refresh") == 1
    assert events.count("uth.session.revoked") == store.revoked
    assert events.count("uth.session.miss") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "data", "code"),
    [
        (403, {}, "UTH_ACCESS_DENIED"),
        (200, {"success": True, "body": [1]}, "UTH_INVALID_DATA"),
        (200, {"status": 429}, "UTH_RATE_LIMITED"),
        (503, {}, "UTH_UNAVAILABLE"),
    ],
)
async def test_error_is_not_a_holiday(status: int, data: dict, code: str) -> None:
    api, login, store = reader(lambda _: httpx.Response(status, json=data))
    with pytest.raises(SessionError, match=code):
        await api.schedule(1, DAY)
    assert login.count == 1 and store.revoked == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [Provider.COURSE, Provider.THNN])
async def test_moodle_ajax(provider: Provider) -> None:
    start = datetime(2026, 12, 30, tzinfo=UTC)
    ts = int(start.timestamp())

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == (
            "courses.ut.edu.vn" if provider == Provider.COURSE else "thnn.ut.edu.vn"
        )
        assert request.url.path == "/lib/ajax/service.php"
        assert request.headers["cookie"] == "MoodleSession=fixture"
        if request.url.params["sesskey"] == "token1":
            return httpx.Response(
                200, json=[{"error": True, "exception": {"errorcode": "invalidsesskey"}}]
            )
        payload = json.loads(request.content)
        assert [i["args"]["month"] for i in payload] == ["12", "1"]
        assert payload[1] == {
            "index": 1,
            "methodname": "core_calendar_get_calendar_monthly_view",
            "args": {"courseid": 1, "year": "2027", "month": "1", "day": 1, "view": "month"},
        }
        events = [
            {"id": i, "timesort": ts + offset} for i, offset in enumerate([604800, 0, 604801, -1])
        ]
        return httpx.Response(
            200, json=[{"error": False, "data": {"weeks": [{"days": [{"events": events}]}]}}] * 2
        )

    api, login, _ = reader(handler)
    assert [e["id"] for e in await api.deadlines(1, provider, start)] == [1, 0]
    assert login.count == 2


@pytest.mark.asyncio
async def test_portal_blocks_repeated_login_until_credentials_change() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert json.loads(request.content)["deviceId"] == str(uuid5(DEVICE_NAMESPACE, "0042:usera"))
        return httpx.Response(200, json={"success": True})

    store = Store()
    sessions = Sessions(store, UthLogin(httpx.MockTransport(handler)))
    for _ in range(2):
        with pytest.raises(SessionError, match="OTP_REQUIRED"):
            await sessions.get(7, PORTAL)
    assert calls == 1
    store.revision += timedelta(seconds=1)
    with pytest.raises(SessionError, match="OTP_REQUIRED"):
        await sessions.get(7, PORTAL)
    assert calls == 2


@pytest.mark.asyncio
async def test_missing_daily_lookup_keeps_week() -> None:
    item = {"maLopHocPhan": "A", "tuTiet": 1, "denTiet": 3, "ngayBatDauHoc": "07/12/2026"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("tuan"):
            return httpx.Response(200, json={"success": True, "body": [item]})
        return httpx.Response(503)

    api, _, _ = reader(handler)
    assert await api.week(1, DAY) == [item]


@pytest.mark.asyncio
async def test_moodle_login_redirect_refreshes_only_once() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/index.php":
            return httpx.Response(200, text="login")
        return httpx.Response(303, headers={"Location": "/login/index.php"})

    api, login, store = reader(handler)
    with pytest.raises(SessionError, match="SESSION_REJECTED"):
        await api.months(1, Provider.COURSE, [DAY])
    assert login.count == store.revoked == 2


@pytest.mark.asyncio
async def test_inflight_month_is_shared_only_until_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api, _, _ = reader(lambda _: httpx.Response(500))
    start = datetime(2026, 12, 2, tzinfo=UTC)
    gate = asyncio.Event()
    calls = []

    async def months(uid, provider, dates, *, revision):
        calls.append((uid, provider, tuple(dates), revision))
        await gate.wait()
        event = {"id": len(calls), "timesort": int(start.timestamp()) + 2 * 86400}
        return [{"data": {"weeks": [{"days": [{"events": [event]}]}]}}]

    monkeypatch.setattr(api, "months", months)

    def read(uid=1, provider=Provider.COURSE, first=start, days=7, revision=start):
        return asyncio.create_task(api.deadlines(uid, provider, first, days, revision=revision))

    leader = read()
    followers = [
        read(),
        read(days=1),
        read(uid=2),
        read(provider=Provider.THNN),
        read(first=start + timedelta(days=31)),
        read(revision=start + timedelta(seconds=1)),
    ]
    await asyncio.sleep(0)
    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader
    gate.set()
    results = await asyncio.gather(*followers)
    assert len(calls) == len(set(calls)) == 5
    assert results[0][0]["id"] == 5 and results[1] == []
    assert not api._pending
    assert (await read())[0]["id"] == 6
    assert len(calls) == 6
    await api.close()


@pytest.mark.asyncio
async def test_inflight_failure_and_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    api, _, _ = reader(lambda _: httpx.Response(500))
    start = datetime(2026, 12, 2, tzinfo=UTC)
    calls = 0
    waiting = asyncio.Event()

    async def months(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise SessionError("UTH_TIMEOUT")
        waiting.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(api, "months", months)

    async def read():
        return await api.deadlines(1, Provider.THNN, start, revision=start)

    with pytest.raises(SessionError, match="UTH_TIMEOUT"):
        await read()
    task = asyncio.create_task(read())
    await asyncio.wait_for(waiting.wait(), 1)
    await api.close()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert calls == 2 and not api._pending
