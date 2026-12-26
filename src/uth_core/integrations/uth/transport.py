import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime
from math import ceil
from time import monotonic, time

import httpx
import structlog

from uth_core.integrations.uth import moodle, portal
from uth_core.integrations.uth.responses import RejectedSession
from uth_core.modules.sessions import Credentials, Provider, RateLimited, Session, SessionError


def retry_seconds(value: str | None) -> int:
    try:
        return max(1, int(value or ""))
    except ValueError:
        try:
            return max(1, ceil(parsedate_to_datetime(value or "").timestamp() - time()))
        except (TypeError, ValueError, OverflowError, OSError):
            return 300


class VerificationCooldown(SessionError):
    def __init__(self, remaining: float) -> None:
        super().__init__("VERIFICATION_REQUIRED")
        self.retry_after = ceil(remaining)


class BorrowedTransport(httpx.AsyncBaseTransport):
    """Each login owns its cookies. Lifespan owns the shared connection pool."""

    def __init__(self, pool: httpx.AsyncBaseTransport, provider: Provider, operation: str) -> None:
        self.pool = pool
        self.provider = provider
        self.operation = operation

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        # Measure each wire request (including redirects) up to the response headers.
        log = structlog.get_logger().bind(
            provider=self.provider.value,
            operation=self.operation,
            method=request.method,
            transport=getattr(self.pool, "backend", "httpx"),
        )
        start = monotonic()
        try:
            response = await self.pool.handle_async_request(request)
        except VerificationCooldown as exc:
            log.info("uth.request.skipped", challenge=True, retry_after=exc.retry_after)
            raise
        except (Exception, asyncio.CancelledError) as exc:
            log.warning(
                "uth.request.failed",
                error_type=type(exc).__name__,
                duration_ms=round((monotonic() - start) * 1000),
            )
            raise
        status = response.status_code
        challenge = response.headers.get("cf-mitigated", "").strip().lower() == "challenge"
        if self.operation == "status":
            ok = status == 200 or (self.provider == Provider.PORTAL and status == 401)
        else:
            ok = status < 400
        log = log.bind(upstream_status=status, duration_ms=round((monotonic() - start) * 1000))
        if ok and not challenge:
            log.info("uth.request.completed")
        else:
            log.warning("uth.request.failed", challenge=challenge)
        return response


class UthLogin:
    def __init__(
        self,
        pool: httpx.AsyncBaseTransport,
        concurrency: int = 3,
        *,
        moodle_pools: dict[Provider, httpx.AsyncBaseTransport] | None = None,
    ) -> None:
        self.pool = pool
        self.moodle_pools = (
            moodle_pools
            if moodle_pools is not None
            else {Provider.COURSE: pool, Provider.THNN: pool}
        )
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
        log = structlog.get_logger().bind(provider=provider.value)
        try:
            async with self.connection(provider, operation="login") as http:
                if provider == Provider.PORTAL:
                    session = await portal.login(http, user_id, credentials, verification)
                else:
                    session = await moodle.login(http, provider, credentials)
        except Exception as exc:
            log.warning("uth.login.failed", error_type=type(exc).__name__)
            raise
        log.info("uth.login.completed")
        return session

    @asynccontextmanager
    async def connection(
        self, provider: Provider, *, operation: str
    ) -> AsyncIterator[httpx.AsyncClient]:
        pool = self.pool if provider == Provider.PORTAL else self.moodle_pools[provider]
        reading = operation != "login"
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
                    operation=operation,
                    upstream_status=response.status_code,
                    response_kind=kind,
                    challenge=challenge,
                )
            if challenge:
                raise SessionError("VERIFICATION_REQUIRED")
            if reading and response.status_code == 401:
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
                    transport=BorrowedTransport(pool, provider, operation),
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
