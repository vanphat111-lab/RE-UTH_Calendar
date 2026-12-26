"""Moodle network adapter. Cookie jars and redirect checks belong to the caller."""

from time import monotonic

import httpx
from curl_cffi import CurlOpt
from curl_cffi.requests import AsyncSession
from curl_cffi.requests.exceptions import RequestException, Timeout
from curl_cffi.requests.impersonate import BrowserTypeLiteral

from uth_core.integrations.uth.transport import VerificationCooldown, retry_seconds
from uth_core.modules.sessions import SessionError

CONFLICTING_REQUEST_HEADERS = {
    "user-agent",
    "accept",
    "accept-encoding",
    "accept-language",
    "sec-ch-ua",
    "sec-ch-ua-mobile",
    "sec-ch-ua-platform",
}

STALE_RESPONSE_HEADERS = {
    b"content-encoding",
    b"content-length",
    b"transfer-encoding",
}


class MoodleTransport(httpx.AsyncBaseTransport):
    backend = "curl_cffi"

    def __init__(
        self,
        concurrency: int,
        impersonate: BrowserTypeLiteral = "chrome",
    ) -> None:
        self._session = AsyncSession(
            max_clients=concurrency + 1,
            trust_env=False,
            curl_options={CurlOpt.PROXY: ""},
            discard_cookies=True,
            allow_redirects=False,
            impersonate=impersonate,
        )
        self._blocked_until = 0.0

    async def aclose(self) -> None:
        await self._session.close()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        remaining = self._blocked_until - monotonic()
        if remaining > 0:
            raise VerificationCooldown(remaining)

        method = request.method
        if method not in ("GET", "POST"):
            raise SessionError("UTH_HTTP_ERROR")

        timeout = request.extensions.get("timeout", {}).get("read") or 15

        request_headers = [
            (k, v)
            for k, v in request.headers.multi_items()
            if k.lower() not in CONFLICTING_REQUEST_HEADERS
        ]

        try:
            response = await self._session.request(
                method,
                str(request.url),
                headers=request_headers,
                data=await request.aread() if method == "POST" else None,
                timeout=timeout,
                quote=False,
            )
        except Timeout:
            raise httpx.ReadTimeout("Moodle timeout", request=request) from None
        except RequestException:
            raise httpx.TransportError("Moodle transport failure", request=request) from None

        response_headers = httpx.Headers(
            [
                (k, v)
                for k, v in response.headers.raw
                if v is not None and k.lower() not in STALE_RESPONSE_HEADERS
            ]
        )

        if response_headers.get("cf-mitigated", "").strip().lower() == "challenge":
            delay = max(
                60,
                retry_seconds(response_headers["retry-after"])
                if "retry-after" in response_headers
                else 0,
            )
            self._blocked_until = max(self._blocked_until, monotonic() + delay)

        return httpx.Response(
            response.status_code,
            headers=response_headers,
            content=response.content,
            request=request,
        )
