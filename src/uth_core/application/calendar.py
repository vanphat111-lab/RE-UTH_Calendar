import asyncio
from typing import Any, Protocol
from uuid import UUID

from uth_core.integrations.caldera import Caldera, CalendarError


class CalendarStore(Protocol):
    async def subscription(
        self, uid: int, *, create=False, changes=None, sync=False, delete=False
    ) -> Any: ...
    async def observe(self, uid, scope, periods, rows, stamp) -> bool: ...


def sources(row) -> dict[str, bool]:
    return {name: bool(row and row[name + "_since"] is not None) for name in ("portal", "deadline")}


class Calendar:
    def __init__(self, store: CalendarStore, client: Caldera):
        self.store = store
        self.client = client
        self.wake = asyncio.Event()

    async def observe(self, uid, scope, periods, rows, stamp):
        if await self.store.observe(uid, scope, periods, rows, stamp):
            self.wake.set()

    async def subscription(self, uid: int, *, create=False, changes=None, sync=False, delete=False):
        if (create or sync or changes and any(changes.values())) and not self.client.enabled:
            raise CalendarError("CALDERA_NOT_CONFIGURED", 503)
        row = await self.store.subscription(
            uid, create=create, changes=changes, sync=sync, delete=delete
        )
        if delete or changes or sync:
            self.wake.set()
        return row

    async def external(self, uid: int, *, connect=False) -> UUID:
        row = await self.subscription(uid, create=connect)
        if not row:
            raise CalendarError("CALENDAR_NOT_CONNECTED", 409)
        if row["delete_pending"] and not connect:
            raise CalendarError("CLEANUP_PENDING", 409)
        return row["external_id"]

    async def calendars(self, uid: int, account: UUID):
        ext = await self.external(uid)
        calendars = await self.client.listing(ext, "calendars", account_id=str(account))
        enabled = {
            d.get("calendarId")
            for d in await self.client.listing(ext, "destinations")
            if d.get("enabled") and d.get("accountId") == str(account)
        }
        return [
            dict(c, selected=c["providerCalendarId"] in enabled)
            for c in calendars
            if c.get("readOnly") is False
            and c.get("writeAccess") not in ("denied", "unknown")
            and isinstance(c.get("providerCalendarId"), str)
        ]

    async def connect(self, uid: int, provider: str, apple: dict | None):
        if apple is None and not self.client.redirect:
            raise CalendarError("CALDERA_REDIRECT_NOT_CONFIGURED", 503)
        ext = await self.external(uid, connect=True)
        if apple:
            result = await self.client.request(ext, "POST", "auth/apple/connect", body=apple)
            if not result.get("account_id"):
                raise CalendarError("INVALID_CALDERA_RESPONSE")
            return {"account_id": result["account_id"]}
        result = await self.client.request(
            ext, "GET", f"auth/{provider}/url", params={"redirect_uri": self.client.redirect}
        )
        if not str(result.get("url")).startswith("https://"):
            raise CalendarError("INVALID_CALDERA_RESPONSE")
        return dict(provider=provider, url=result["url"])

    async def select(self, uid: int, account: UUID, calendar_id: str):
        ext = await self.external(uid)
        if not any(
            c["providerCalendarId"] == calendar_id for c in await self.calendars(uid, account)
        ):
            raise CalendarError("CALENDAR_NOT_WRITABLE", 422)
        await self.client.request(
            ext, "PUT", f"sync/destinations/{account}", body={"calendar_id": calendar_id}
        )

    async def cleanup(self, uid: int):
        row = await self.subscription(uid)
        if not row or not row["delete_pending"]:
            return dict(status="completed" if not row else "idle")
        result = await self.client.request(row["external_id"], "GET", "sync/calendars/cleanup")
        if result.get("status") in (None, "idle", "not_requested"):
            return {"status": "pending"}
        return result
