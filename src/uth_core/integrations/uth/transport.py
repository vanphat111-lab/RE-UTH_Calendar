import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime
from math import ceil
from time import monotonic, time

import httpx
import structlog

from uth_core.integrations.uth import moodle, portal
from uth_core.modules.sessions import Credentials, Provider, RateLimited, Session, SessionError


def retry_seconds(value: str | None) -> int:
    try:
        return max(1, int(value or ""))
    except ValueError:
        try:
            return max(1, ceil(parsedate_to_datetime(value or "").timestamp() - time()))
        except (TypeError, ValueError, OverflowError, OSError):
            return 300


class BorrowedTransport(httpx.AsyncBaseTransport):
    """Each login owns its cookies. Lifespan owns the shared connection pool."""

    def __init__(self, pool: httpx.AsyncBaseTransport) -> None:
        self.pool = pool

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self.pool.handle_async_request(request)


class UthLogin:
    def __init__(self, pool: httpx.AsyncBaseTransport, concurrency: int = 3) -> None:
        self.pool = pool
        self.slots = {p: asyncio.Semaphore(concurrency) for p in Provider}
        self.resume = {p: 0.0 for p in Provider}

    def _check(self, provider: Provider) -> None:
        delay = self.resume[provider] - monotonic()
        if delay > 0:
            raise RateLimited(ceil(delay))

    async def login(
        self,
        user_id: int,
        provider: Provider,
        credentials: Credentials,
        verification: str | None = None,
    ) -> Session:
        async with self.connection(provider) as http:
            if provider == Provider.PORTAL:
                return await portal.login(http, user_id, credentials, verification)
            return await moodle.login(http, provider, credentials)

    @asynccontextmanager
    async def connection(
        self, provider: Provider, *, reading: bool = False
    ) -> AsyncIterator[httpx.AsyncClient]:
        origin = portal.ORIGIN if provider == Provider.PORTAL else moodle.ORIGINS[provider]

        async def guard(request: httpx.Request) -> None:
            self._check(provider)
            if str(request.url.copy_with(path="/", query=None, fragment=None)) != origin + "/":
                raise SessionError("UTH_INVALID_REDIRECT")

        async def check(response: httpx.Response) -> None:
            if response.status_code == 429:
                raise portal.Throttled(response.headers.get("Retry-After"))
            challenge = response.headers.get("cf-mitigated", "").strip().lower() == "challenge"
            if challenge or response.status_code == 403:
                mime = response.headers.get("content-type", "").partition(";")[0].lower()
                kind = "json" if "json" in mime else "html" if mime == "text/html" else "other"
                structlog.get_logger().warning(
                    "uth.access.denied",
                    provider=provider.value,
                    operation="read" if reading else "login",
                    upstream_status=response.status_code,
                    response_kind=kind,
                    challenge=challenge,
                )
            if challenge:
                raise SessionError("VERIFICATION_REQUIRED")
            if reading and (
                response.status_code == 401
                or (provider != Provider.PORTAL and response.status_code == 403)
            ):
                raise RejectedSession("SESSION_REJECTED")
            if response.status_code == 403:
                raise SessionError("UTH_ACCESS_DENIED")
            if response.status_code == 503 and provider != Provider.PORTAL and reading:
                raise portal.Throttled(response.headers.get("Retry-After"))
            if response.status_code >= 500:
                raise SessionError("UTH_UNAVAILABLE")
            if response.status_code == 401:
                raise SessionError("INVALID_CREDENTIALS")
            if response.status_code >= 400 and not (
                provider == Provider.PORTAL and response.status_code == 400
            ):
                raise SessionError("UTH_HTTP_ERROR")

        self._check(provider)
        try:
            async with (
                asyncio.timeout(45),
                self.slots[provider],
                httpx.AsyncClient(
                    base_url=origin,
                    headers={"User-Agent": portal.USER_AGENT}
                    if provider == Provider.PORTAL
                    else None,
                    transport=BorrowedTransport(self.pool),
                    trust_env=False,
                    timeout=15,
                    follow_redirects=provider != Provider.PORTAL,
                    max_redirects=5,
                    event_hooks={"request": [guard], "response": [check]},
                ) as http,
            ):
                yield http
        except portal.Throttled as exc:
            delay = retry_seconds(exc.args[0])
            self.resume[provider] = max(self.resume[provider], monotonic() + delay)
            raise RateLimited(delay) from None
        except (httpx.TimeoutException, TimeoutError):
            self.resume[provider] = max(self.resume[provider], monotonic() + 1)
            raise SessionError("UTH_TIMEOUT") from None
        except httpx.HTTPError:
            raise SessionError("UTH_UNAVAILABLE") from None


class RejectedSession(SessionError):
    """An authenticated read lost its session. Login failures are separate."""
