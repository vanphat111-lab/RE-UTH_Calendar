import re
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser

import httpx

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


async def login(http: httpx.AsyncClient, provider: Provider, credentials: Credentials) -> Session:
    url = "/login/index.php"
    form = Form()
    form.feed((await http.get(url, headers={"Accept": HTML_ACCEPT}, timeout=20)).text)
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
    returned_form = Form()
    returned_form.feed(result.text)
    if result.url.path == url or returned_form.token or result.status_code == 401:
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
