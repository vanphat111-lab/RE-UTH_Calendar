import hashlib
import json
from uuid import UUID

import httpx


class CalendarError(Exception):
    def __init__(self, code: str, status: int = 502, retry: int | None = None):
        super().__init__(code)
        self.status = status
        self.retry = retry


class Caldera:
    def __init__(self, http: httpx.AsyncClient, url: str, key: str, redirect: str):
        self.http = http
        self.url = url.rstrip("/")
        self.key = key
        self.redirect = redirect

    @property
    def enabled(self) -> bool:
        return bool(self.key and self.url.startswith(("http://", "https://")))

    async def request(
        self, ext: UUID, method: str, path: str, *, params=None, body=None, status=(200,)
    ) -> dict:
        if not self.enabled:
            raise CalendarError("CALDERA_NOT_CONFIGURED", 503)
        try:
            response = await self.http.request(
                method,
                self.url + "/v1/" + path,
                params=params,
                json=body,
                headers={"Authorization": f"Bearer {self.key}", "X-End-User-Id": str(ext)},
                timeout=15,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise CalendarError("CALDERA_UNAVAILABLE", 503) from None
        code = response.status_code
        if code == 429:
            delay = response.headers.get("Retry-After", "")
            raise CalendarError(
                "CALDERA_RATE_LIMITED",
                429,
                int(delay) if delay.isascii() and delay.isdigit() and len(delay) < 10 else 60,
            )
        if code not in status:
            if code >= 500:
                raise CalendarError("CALDERA_UNAVAILABLE", 503)
            if code == 401 and path == "auth/apple/connect":
                raise CalendarError("INVALID_APPLE_CREDENTIALS", 422)
            raise CalendarError(f"CALDERA_HTTP_{code}", code if code in (404, 409, 422) else 502)
        if code in (204, 404):
            return {}
        try:
            data = response.json()
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        raise CalendarError("INVALID_CALDERA_RESPONSE")

    async def batch(self, ext: UUID, changes: list[dict]) -> None:
        changes = sorted(changes, key=lambda item: item["uid"])
        digest = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()
        result = await self.request(
            ext,
            "PUT",
            f"sync/sources/uth/batches/{digest}",
            body={"changes": changes},
            status=(202,),
        )
        if result.get("batch_id") != digest:
            raise CalendarError("INVALID_BATCH_RECEIPT")

    async def listing(self, ext: UUID, kind: str, **params) -> list[dict]:
        data = await self.request(
            ext, "GET", "sync/destinations" if kind == "destinations" else kind, params=params
        )
        items = data.get(kind)
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise CalendarError("INVALID_CALDERA_RESPONSE")
        return items

    async def pause(self, ext: UUID) -> None:
        for destination in await self.listing(ext, "destinations"):
            if not destination.get("enabled"):
                continue
            try:
                account = UUID(str(destination.get("accountId")))
            except ValueError:
                raise CalendarError("INVALID_CALDERA_RESPONSE") from None
            await self.request(ext, "DELETE", f"sync/destinations/{account}", status=(204, 404))
