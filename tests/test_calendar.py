import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4, uuid5

import httpx
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet
from sqlalchemy import text

from uth_core.bootstrap.app import create_app
from uth_core.infrastructure.calendar_sync import Publisher
from uth_core.infrastructure.calendar_worker import Scanner
from uth_core.modules.calendar_events import PORTAL_TZ, deadline_event, upsert_change
from uth_core.modules.calendar_scan import allowed_sources, deadline_plan, moodle_rows, portal_plan
from uth_core.modules.sessions import Provider

db = pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
pytestmark = pytest.mark.asyncio
BASE = "/v1/calendar"
DAY = datetime(2027, 1, 11, 12, 30, tzinfo=PORTAL_TZ)
LESSON = {
    "tuGio": "07:00",
    "denGio": "09:00",
    "tenMonHoc": "Toán",
    "maLopHocPhan": "ABC",
    "tuTiet": 1,
    "denTiet": 3,
    "ngayBatDauHoc": "11/01/2027",
}
EVENT = {
    "id": 4,
    "timesort": int(DAY.timestamp()),
    "name": "[11:01] Bài 1",
    "modulename": "quiz",
    "url": "https://courses.ut.edu.vn/mod/quiz/view.php?id=4&sesskey=private",
}


async def test_mapping_and_windows():
    key = uuid4()
    mapped = deadline_event(str(key), EVENT, "course")
    assert mapped
    uid, component = mapped
    assert uid == str(uuid5(key, "moodle:course:4"))
    event = upsert_change(dict(uid=uid, component=component, version=3))["event"]
    assert event["start"] == {"date": "2027-01-11"} and event["end"] == {"date": "2027-01-12"}
    assert event["title"] == "[12:30] Bài 1" and "private" not in event["sourceUrl"]
    assert allowed_sources(DAY.replace(hour=1)) == ([], False)
    assert allowed_sources(DAY.replace(hour=21)) == (["portal"], True)
    assert allowed_sources(DAY.replace(hour=0)) == (["course", "thnn"], True)
    assert portal_plan(DAY, {}, None) == ("month", DAY.date().replace(day=1))
    assert len(deadline_plan(DAY, "course", str(key), {}, DAY)) == 4
    first = DAY.replace(day=1)
    days = [
        dict(timestamp=int((first + timedelta(days=i)).timestamp()), events=[]) for i in range(31)
    ]
    days[10]["events"] = [EVENT]
    raw = [{"error": False, "data": {"date": {"year": 2027, "mon": 1}, "weeks": [{"days": days}]}}]
    assert moodle_rows([first.date()], raw, DAY)[1]
    days.pop()
    assert moodle_rows([first.date()], raw, DAY) == ([EVENT], {})


class Remote:
    def __init__(self):
        self.account = str(uuid4())
        self.calls = []
        self.fail = False
        self.done = False

    def handle(self, request):
        self.calls.append(request)
        assert request.headers["Authorization"] == "Bearer caldera"
        path = request.url.path
        if path.startswith("/v1/sync/sources/"):
            if self.fail:
                raise httpx.ReadTimeout("lost")
            return httpx.Response(202, json={"batch_id": path.split("/")[-1]})
        if request.method == "DELETE" and path.startswith("/v1/sync/destinations/"):
            return httpx.Response(204)
        if path == "/v1/sync/calendars":
            return httpx.Response(202, json={"status": "deleting"})
        responses = {
            "/v1/accounts": {"accounts": [{"id": self.account}]},
            "/v1/auth/google/url": {"url": "https://example.org/auth"},
            "/v1/auth/apple/connect": {"account_id": self.account},
            "/v1/calendars": {
                "calendars": [
                    {"readOnly": False, "providerCalendarId": "good"},
                    {"readOnly": False, "providerCalendarId": "blocked", "writeAccess": "unknown"},
                ]
            },
            "/v1/sync/destinations": {
                "destinations": [{"enabled": True, "accountId": self.account, "calendarId": "good"}]
            },
            f"/v1/sync/destinations/{self.account}": {"enabled": True},
            "/v1/sync/calendars/cleanup": {"status": "completed" if self.done else "deleting"},
        }
        return httpx.Response(200, json=responses[path])


@pytest_asyncio.fixture
async def linked(monkeypatch):
    cid = uuid4().hex
    monkeypatch.setenv("CLIENT_TOKENS", json.dumps({cid: "api"}))
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("CALDERA_API_URL", "https://caldera.test")
    monkeypatch.setenv("CALDERA_API_KEY", "caldera")
    monkeypatch.setenv("CALDERA_REDIRECT_URI", "https://example.org/done")
    app = create_app()
    remote = Remote()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.MockTransport(remote.handle)) as backend,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer api", "X-End-User-Id": "one"},
        ) as http,
    ):
        state = app.state
        state.calendar.client.http = backend
        async with state.engine.begin() as conn:
            uid = await conn.scalar(
                text("INSERT INTO users(client_id,external_id) VALUES (:c,'one') RETURNING id"),
                dict(c=cid),
            )
            await conn.execute(
                text(
                    "INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted) VALUES (:uid,'a','b')"
                ),
                dict(uid=uid),
            )
        try:
            yield state, http, remote, uid
        finally:
            async with state.engine.begin() as conn:
                await conn.execute(
                    text(
                        "DELETE FROM caldera_cleanups WHERE external_id IN (SELECT external_id FROM calendar_subscriptions WHERE user_id=:uid)"
                    ),
                    dict(uid=uid),
                )
                await conn.execute(text("DELETE FROM users WHERE id=:uid"), dict(uid=uid))


@db
async def test_routes(linked):
    state, http, remote, uid = linked
    assert (await http.post(BASE + "/connect/google")).json()["data"]["url"].startswith("https")
    assert (
        await http.post(
            BASE + "/connect/apple",
            json={"email": "apple@example.org", "app_specific_password": "private"},
        )
    ).status_code == 200
    assert (await http.get(BASE + "/accounts")).json()["data"]["accounts"][0][
        "id"
    ] == remote.account
    assert (await http.get(BASE)).json()["data"]["connected"]
    cals = await http.get(f"{BASE}/accounts/{remote.account}/calendars")
    assert len(cals.json()["data"]["calendars"]) == 1
    path = f"{BASE}/destinations/{remote.account}"
    assert (await http.put(path, json={"calendar_id": "blocked"})).status_code == 422
    assert (await http.put(path, json={"calendar_id": "good"})).status_code == 204
    ext = await state.calendar.external(uid)
    assert all(r.headers["X-End-User-Id"] == str(ext) for r in remote.calls)
    assert (await http.post(BASE + "/sync")).status_code == 409
    assert (await http.patch(BASE + "/sources", json={"portal": True})).json()["data"][
        "sources"
    ] == {"portal": True, "deadline": False}
    assert (await http.post(BASE + "/sync")).status_code == 202


async def events(state, ext):
    async with state.engine.connect() as conn:
        return (
            await conn.execute(
                text("SELECT * FROM calendar_events WHERE external_id=:ext ORDER BY uid"),
                dict(ext=ext),
            )
        ).all()


@db
async def test_observe_all_reads_and_retry(linked, monkeypatch):
    state, http, remote, uid = linked
    school = state.uth_calendar
    lesson = LESSON.copy()
    calls = []

    async def read(user, provider, operation, *args, **kwargs):
        calls.append(operation)
        if provider == Provider.PORTAL:
            return [lesson.copy()] if lesson else []
        return [{"error": False, "data": {"weeks": [{"days": [{"events": [EVENT]}]}]}}]

    monkeypatch.setattr(school, "_read", read)
    await http.patch(BASE + "/sources", json={"portal": True, "deadline": True})
    ext = await state.calendar.external(uid)
    day = "/v1/schedules/day?date=2027-01-11"
    assert (await http.get(day)).status_code == 200
    (first,) = await events(state, ext)
    assert calls == ["schedule.day"]
    publisher = Publisher(state.engine, state.calendar)
    remote.fail = True
    assert await publisher.publish()
    original = remote.calls[-1]
    lesson.update(id=12, tenPhong="P.102")
    assert (await http.get(day.replace("day", "week"))).status_code == 200
    (second,) = await events(state, ext)
    assert second.uid == first.uid and second.version > first.version
    remote.fail = False
    await state.calendar.subscription(uid, sync=True)
    assert await Publisher(state.engine, state.calendar).publish()
    assert remote.calls[-1].url == original.url
    assert json.loads(remote.calls[-1].content) == json.loads(original.content)
    assert not (await events(state, ext))[0].published
    assert await publisher.publish()
    assert (await events(state, ext))[0].published
    lesson.clear()
    await http.get(day)
    assert len(await events(state, ext)) == 1 and not await publisher.publish()
    assert (await http.get("/v1/deadlines?start_date=2027-01-11")).status_code == 200
    assert len(await events(state, ext)) == 3
    assert not state.deliveries._streams
    assert await publisher.publish()
    assert len(json.loads(remote.calls[-1].content)["changes"]) == 2
    await http.patch(BASE + "/sources", json={"portal": False})
    lesson.update(LESSON, id=55, maLopHocPhan="other")
    assert (await http.get(day)).status_code == 200
    assert len(await events(state, ext)) == 3

    async def broken(*args):
        raise RuntimeError

    school.observe = broken
    assert (await http.get(day)).status_code == 200


@db
async def test_scan_and_cleanup(linked, monkeypatch):
    state, http, remote, uid = linked
    await http.patch(BASE + "/sources", json={"portal": True})
    ext = await state.calendar.external(uid)
    school = state.uth_calendar
    calls = []

    async def read(user, provider, operation, *args, **kwargs):
        calls.append(operation)
        return []

    monkeypatch.setattr(school, "_read", read)
    scanner = Scanner(state.engine, school)
    now = datetime.now(UTC).astimezone(PORTAL_TZ)
    await scanner.tick(now.replace(hour=2))
    assert not calls
    await scanner.tick(now.replace(hour=10))
    assert calls == ["schedule.month"]
    async with state.engine.connect() as conn:
        assert (
            await conn.scalar(
                text("SELECT count(*) FROM calendar_scan_coverage WHERE external_id=:ext"),
                dict(ext=ext),
            )
            == 1
        )
    assert (await http.delete(BASE)).status_code == 202
    assert (await http.patch(BASE + "/sources", json={"portal": True})).status_code == 409
    pub = Publisher(state.engine, state.calendar)
    assert await pub.cleanup()
    assert (await http.get(BASE + "/cleanup")).json()["data"]["status"] == "deleting"
    async with state.engine.begin() as conn:
        await conn.execute(
            text("UPDATE caldera_cleanups SET retry_at=now() WHERE external_id=:ext"), dict(ext=ext)
        )
    remote.done = True
    assert await pub.cleanup()
    assert await state.calendar.subscription(uid) is None
    assert sum(r.method == "DELETE" for r in remote.calls) == 1


@db
async def test_account_replacement_only_pauses(linked):
    from uth_core.infrastructure.accounts import _replace_user

    state, http, remote, uid = linked
    assert (await http.patch(BASE + "/sources", json={})).status_code == 422
    await http.patch(BASE + "/sources", json={"portal": True})
    ext = await state.calendar.external(uid)
    async with state.engine.begin() as conn:
        new_uid = await _replace_user(conn, uid, True)
    assert new_uid != uid
    assert await Publisher(state.engine, state.calendar).cleanup()
    assert [r.url.path for r in remote.calls if r.method == "DELETE"] == [
        f"/v1/sync/destinations/{remote.account}"
    ]
    assert all(r.headers["X-End-User-Id"] == str(ext) for r in remote.calls)
    async with state.engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE id=:uid"), dict(uid=new_uid))


@db
async def test_background_and_manual_share_event_versions(linked, monkeypatch):
    state, http, remote, uid = linked
    await http.patch(BASE + "/sources", json={"deadline": True})
    ext = await state.calendar.external(uid)

    async def read(*args, **kwargs):
        return [{"error": False, "data": {"weeks": [{"days": [{"events": [EVENT]}]}]}}]

    monkeypatch.setattr(state.uth_calendar, "_read", read)
    await state.deadlines.read_source(uid, "course", DAY, 7)
    (first,) = await events(state, ext)
    await http.get("/v1/deadlines?start_date=2027-01-11")
    current = await events(state, ext)
    assert len(current) == 2
    assert next(r.version for r in current if r.uid == first.uid) == first.version
    pub = Publisher(state.engine, state.calendar)
    assert await pub.publish()
    await state.deadlines.read_source(uid, "course", DAY, 7)
    assert not await pub.publish()


@db
async def test_batch_limit_and_stale_read(linked):
    state, http, remote, uid = linked
    old = datetime.now(UTC) - timedelta(minutes=1)
    await http.patch(BASE + "/sources", json={"deadline": True})
    ext = await state.calendar.external(uid)
    rows = [dict(EVENT, id=i) for i in range(1, 102)]
    await state.calendar.observe(uid, "course", [], rows, old)
    assert not await events(state, ext)
    await state.calendar.observe(uid, "course", [], rows, datetime.now(UTC))
    publisher = Publisher(state.engine, state.calendar)
    assert await publisher.publish()
    assert await publisher.publish()
    assert not await publisher.publish()
    batches = [json.loads(r.content)["changes"] for r in remote.calls]
    assert list(map(len, batches)) == [100, 1]
    assert len({item["uid"] for batch in batches for item in batch}) == 101
    assert all(e.published for e in await events(state, ext))


@db
async def test_publisher_wakes_without_sse(linked, monkeypatch):
    state, http, remote, uid = linked
    await http.patch(BASE + "/sources", json={"portal": True})
    ext = await state.calendar.external(uid)

    async def read(*args, **kwargs):
        return [dict(LESSON, id=12)]

    monkeypatch.setattr(state.uth_calendar, "_read", read)
    publisher = Publisher(state.engine, state.calendar)
    task = asyncio.create_task(publisher.run())
    try:
        async with asyncio.timeout(4):
            for _ in range(100):
                if not state.calendar.wake.is_set():
                    break
                await asyncio.sleep(0.01)
            await state.schedules.read(uid, DAY.date(), weekly=False)
            saved = []
            for _ in range(200):
                saved = await events(state, ext)
                if saved and saved[0].published:
                    break
                await asyncio.sleep(0.01)
            assert saved[0].published and len(remote.calls) == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
