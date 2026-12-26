import asyncio
import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet

from uth_core.bootstrap.app import create_app
from uth_core.integrations.weather import WeatherApi
from uth_core.modules.schedule import lesson
from uth_core.modules.sessions import SessionError
from uth_core.modules.users import Access, Identity

HEADERS = {"Authorization": "Bearer first", "X-End-User-Id": "fixture"}
DAY = "/v1/schedules/day?date=2027-01-01"
WEEK = "/v1/schedules/week?date=2027-01-01"
ROW = {
    "ngayBatDauHoc": "01/01/2027",
    "tenMonHoc": "Networks",
    "tenPhong": "A-10",
    "coSoToDisplay": "Cơ sở 1",
    "tuTiet": 1,
    "denTiet": 3,
    "maLopHocPhan": "net",
    "isTamNgung": True,
    "link": "https://courses.ut.edu.vn/",
}


def setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIENT_TOKENS", '{"local":"first"}')
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("WEATHER_API_KEY", raising=False)
    if os.getenv("UTH_TEST_DB") != "1":
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg:///unused")


def test_normalize() -> None:
    item = lesson({**ROW, "tuGio": "07:05:30", "denGio": "invalid", "link": "javascript:example"})
    assert item.start_time == "07:05" and item.end_time is None
    assert item.course_url is None and item.suspended and item.campus == "CS1"
    assert lesson({"tenPhong": "CS2-A"}).campus == "CS2"
    assert lesson({"coSoToDisplay": "CƠ SỞ 3"}).campus == "CS3"
    assert lesson({"tuTiet": 4, "denTiet": 2}).start_period is None


@pytest.mark.asyncio
async def test_weather_cache_and_failures(capsys: pytest.CaptureFixture[str]) -> None:
    from uth_core.infrastructure.logging import configure

    configure("INFO")
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["q"])
        assert req.url.params["lang"] == "vi" and req.url.params["days"] == "2"
        if len(calls) == 2:
            raise httpx.ReadTimeout("offline")
        if len(calls) == 3:
            return httpx.Response(200, json={"forecast": {}})
        return httpx.Response(
            200,
            json={
                "forecast": {
                    "forecastday": [
                        {
                            "hour": [
                                {
                                    "time": "2027-01-01 07:00",
                                    "temp_c": 29.5,
                                    "condition": {"text": "Có mây"},
                                }
                            ]
                        }
                    ]
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        assert await WeatherApi(http, None).hourly("CS1") == {}
        service = WeatherApi(http, "private-weather-key")
        result = await asyncio.gather(*(service.hourly("CS1") for _ in range(5)))
        assert calls == ["10.8023,106.7147"]
        assert result[0]["2027-01-01 07:00"].icon == "☁️"
        assert await service.hourly("CS2") == {}
        assert await service.hourly("CS3") == {}
    output = capsys.readouterr().out
    assert "private-weather-key" not in output and "offline" not in output
    events = [json.loads(line)["event"] for line in output.splitlines()]
    assert events.count("weather.request.completed") == 1
    assert events.count("weather.cache.hit") == 4
    assert events.count("weather.request.failed") == 2


class FakeUser:
    async def consume(self, user: Identity) -> Access:
        return Access(1, 0)


@pytest.mark.asyncio
async def test_schedule_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    setup(monkeypatch)
    app = create_app()

    class Fake:
        revision = datetime.now(UTC)

        async def status(self, uid):
            return self.revision

        async def schedule(self, uid, target):
            return []

        async def week(self, uid, target):
            return [{}]

    fake = Fake()
    async with (
        LifespanManager(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        assert (await http.get(DAY)).status_code == 401
        http.headers.update(HEADERS)
        app.state.users = FakeUser()
        service = app.state.schedules
        service.accounts = service.calendar = fake
        for value in ["2027-02-29", "01/01/2027", "20270101"]:
            assert (await http.get("/v1/schedules/day", params={"date": value})).status_code == 422
        assert (await http.get(DAY)).json()["data"]["classes"] == []
        assert (await http.get(WEEK)).json()["code"] == "INVALID_SCHEDULE_DATE"

        async def down(uid, target):
            raise SessionError("UTH_UNAVAILABLE")

        service.calendar.schedule = down
        assert (await http.get(DAY)).status_code == 503

        async def changed(uid, target):
            service.accounts.revision = None
            return []

        service.calendar.schedule = changed
        assert (await http.get(DAY)).json()["code"] == "ACCOUNT_CHANGED"
        assert (await http.get(DAY)).json()["code"] == "ACCOUNT_NOT_LINKED"


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db")
async def test_account_to_schedule_across_restart(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    setup(monkeypatch)
    monkeypatch.setenv("WEATHER_API_KEY", "test")
    headers = {**HEADERS, "X-End-User-Id": uuid4().hex}
    logins = []

    def portal(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/user/login":
            logins.append(1)
            return httpx.Response(
                200, json={"success": True, "token": "fixture.eyJleHAiOjQxMDI0NDQ4MDB9.example"}
            )
        assert request.headers["authorization"] == "Bearer fixture.eyJleHAiOjQxMDI0NDQ4MDB9.example"
        if request.url.path.endswith("tuan"):
            assert request.url.params["date"] == "2026-12-28"
            rows = [ROW]
        else:
            assert request.url.params["date"] == "2027-01-01"
            rows = [
                {**ROW, "tuGio": "07:45:00", "denGio": "10:00"},
                {"tenMonHoc": "Math", "tuTiet": 4, "denTiet": 6},
            ]
        return httpx.Response(200, json={"success": True, "body": rows})

    def weather(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "forecast": {
                    "forecastday": [
                        {
                            "hour": [
                                {
                                    "time": "2027-01-01 07:00",
                                    "temp_c": 28,
                                    "condition": {"text": "Mưa"},
                                }
                            ]
                        }
                    ]
                }
            },
        )

    for restart in (False, True):
        app = create_app()
        async with (
            LifespanManager(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers
            ) as http,
            httpx.AsyncClient(transport=httpx.MockTransport(weather)) as forecast,
        ):
            app.state.accounts.login.pool = httpx.MockTransport(portal)
            app.state.schedules.forecast.http = forecast
            if not restart:
                assert (
                    await http.put(
                        "/v1/account", json={"username": "fixture", "password": "example"}
                    )
                ).status_code == 200
            response = await http.get(DAY)
            assert response.status_code == 200, response.text
            assert response.headers["x-trace-id"] == response.json()["meta"]["trace_id"]
            first, second = response.json()["data"]["classes"]
            assert first["weather"] == {"temperature": 28, "description": "Mưa", "icon": "🌧️"}
            assert first["subject"] == "Networks" and first["suspended"] and first["room"] == "A-10"
            assert (
                second["start_time"] is None
                and second["start_period"] == 4
                and second["weather"] is None
            )
            output = capsys.readouterr().out
            assert "fixture" not in output and "example" not in output
            assert headers["X-End-User-Id"] not in output
            events = [json.loads(line) for line in output.splitlines()]
            assert sum(e["event"] == "uth.login.completed" for e in events) == int(not restart)
            day_logs = [e for e in events if e["trace_id"] == response.headers["x-trace-id"]]
            assert [e["event"] for e in day_logs] == [
                "uth.session.hit",
                "uth.request.completed",
                "weather.request.completed",
                "http.completed",
            ]
            assert day_logs[0]["source"] == "database"
            assert day_logs[1]["operation"] == "schedule.day"
            assert day_logs[1]["duration_ms"] >= 0 and day_logs[1]["upstream_status"] == 200
            week = (await http.get(WEEK)).json()["data"]
            logs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
            assert [e["operation"] for e in logs if "operation" in e] == [
                "schedule.week",
                "schedule.day",
            ]
            assert [e["source"] for e in logs if "source" in e] == ["memory", "memory"]
            assert week["start_date"] == "2026-12-28" and week["end_date"] == "2027-01-03"
            assert len(week["days"]) == 7 and week["days"][0]["classes"] == []
            assert week["days"][4]["classes"][0]["start_time"] == "07:45"
    assert len(logins) == 1
