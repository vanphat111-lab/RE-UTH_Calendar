import re
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser

import httpx

from uth_core.integrations.uth.responses import Record, RejectedSession, Rows, read_json, rows_from
from uth_core.modules.sessions import Credentials, Provider, Session, SessionError

HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
)
ORIGINS = {Provider.COURSE: "https://courses.ut.edu.vn", Provider.THNN: "https://thnn.ut.edu.vn"}


class Form(HTMLParser):
    token: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = dict(attrs)
        if tag == "input" and fields.get("name") == "logintoken":
            self.token = fields.get("value")


def login_form(html: str) -> Form:
    form = Form()
    form.feed(html)
    return form


async def login(http: httpx.AsyncClient, provider: Provider, credentials: Credentials) -> Session:
    url = "/login/index.php"
    page = await http.get(url, headers={"Accept": HTML_ACCEPT}, timeout=20)
    form = login_form(page.text)
    if not form.token:
        raise SessionError("INVALID_MOODLE_FORM")
    result = await http.post(
        url,
        data={
            "anchor": "",
            "logintoken": form.token,
            "username": credentials.username,
            "password": credentials.password,
        },
        timeout=25,
        headers={
            "Accept": HTML_ACCEPT,
            "Origin": ORIGINS[provider],
            "Referer": ORIGINS[provider] + url,
        },
    )
    if result.url.path == url or login_form(result.text).token or result.status_code == 401:
        raise SessionError("INVALID_CREDENTIALS")
    page = await http.get(
        "/my/courses.php",
        timeout=20,
        headers={"Accept": HTML_ACCEPT, "Referer": ORIGINS[provider] + "/my/"},
    )
    match = re.search(r'"sesskey"\s*:\s*"([^"]+)"', page.text)
    cookies = tuple(http.cookies.jar)
    if not match or not cookies or page.url.path == url:
        raise SessionError("INVALID_MOODLE_SESSION")
    expiry = datetime.now(UTC) + timedelta(seconds=7200)
    for cookie in cookies:
        if cookie.expires is not None:
            expiry = min(expiry, datetime.fromtimestamp(cookie.expires, UTC))
    return Session(provider, match[1], expiry, tuple((c.name, c.value or "") for c in cookies))


def monthly_payload(months: list[date]) -> Rows:
    return [
        {
            "index": idx,
            "methodname": "core_calendar_get_calendar_monthly_view",
            "args": {
                "year": str(month.year),
                "month": str(month.month),
                "courseid": 1,
                "day": 1,
                "view": "month",
            },
        }
        for idx, month in enumerate(months)
    ]


def prepare_window(start: datetime, days: int) -> tuple[list[date], int, int]:
    if start.utcoffset() is None or days <= 0:
        raise ValueError("Timezone-aware start and positive days required")
    end = start + timedelta(days=days)
    month = start.date().replace(day=1)
    months = []
    while month <= end.date():
        months.append(month)
        if (month.year, month.month) == (end.year, end.month):
            break
        month = (month + timedelta(days=32)).replace(day=1)
    return months, int(start.timestamp()), int(end.timestamp())


async def request_calendar(http: httpx.AsyncClient, session: Session, payload: Rows) -> Rows:
    http.cookies.update(dict(session.cookies))
    response = await http.post(
        "/lib/ajax/service.php",
        params={"sesskey": session.token},
        headers={"Connection": "close", "Accept": "application/json, text/plain, */*"},
        json=payload,
        timeout=15,
    )
    if response.url.path == "/login/index.php" or (
        response.content.lstrip().startswith(b"<") and login_form(response.text).token
    ):
        raise RejectedSession("SESSION_REJECTED")
    rows = rows_from(read_json(response))
    for item in rows:
        error = item.get("exception")
        if (
            item.get("error")
            and isinstance(error, dict)
            and error.get("errorcode") in ("invalidsesskey", "requireloginerror", "notloggedin")
        ):
            raise RejectedSession("SESSION_REJECTED")
    if len(rows) != len(payload):
        raise SessionError("INCOMPLETE_MOODLE_RESPONSE")
    return rows


def deadline_events(data: Rows, first: int, last: int) -> Rows:
    events: dict[int | str, Record] = {}
    for item in data:
        if item.get("error") or not isinstance(item.get("data"), dict):
            raise SessionError("INVALID_MOODLE_RESPONSE")
        for week in rows_from(item["data"].get("weeks")):
            for day in rows_from(week.get("days")):
                for event in rows_from(day.get("events")):
                    stamp = event.get("timesort")
                    ident = event.get("id")
                    if (
                        type(stamp) is not int
                        or not isinstance(ident, (str, int))
                        or isinstance(ident, bool)
                    ):
                        raise SessionError("INVALID_MOODLE_EVENT")
                    if first <= stamp <= last:
                        events.setdefault(ident, event)
    return sorted(events.values(), key=lambda event: event["timesort"])
