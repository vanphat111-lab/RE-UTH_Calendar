import asyncio
import logging
from datetime import date, datetime
from functools import partial
from html import escape
from random import uniform

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from httpx_sse import aconnect_sse

from uth_telegram.client import Journal, Problem
from uth_telegram.transport import Frontend
from uth_telegram.views import TZ, View, clean, deadlines, inline, schedule

log = logging.getLogger(__name__)


def render(event: str, data: dict, now: datetime, journal: Journal, uid: int) -> list[View]:
    if event == "deadline.reminder":
        sources = (
            data
            if "source" not in data
            else {data["source"]: dict(status="SUCCESS", items=data["items"])}
        )
        return deadlines(
            sources,
            date.fromisoformat(data["start_date"]),
            data["days"],
            now,
            partial(journal.register, uid),
            manual=False,
        )
    if event == "schedule.reminder":
        return schedule(data, now, auto=True)
    if event == "retention.requested":
        request = data["request_id"]
        return [
            View(
                "🔔 <b>Bạn vẫn sử dụng uthCalendar?</b>\nXác nhận trong vòng 48 giờ kể từ khi nhận tin để giữ dữ liệu tài khoản.",
                inline(
                    [("✅ Tôi vẫn sử dụng", "keep:" + request)],
                    [("🗑 Xóa dữ liệu của tôi", "forget:" + request)],
                ),
            )
        ]
    if event == "payment.confirmed":
        return [
            View(
                f"💚 Đã nhận {data['amount']:,}đ · Đơn {clean(data['order_code'])}. Cảm ơn bạn đã ủng hộ!"
            )
        ]
    if event == "payment.closed":
        label = {
            "EXPIRED": "đã hết hạn",
            "CANCELLED": "đã bị hủy",
            "TIMED_OUT": "chưa xác định được kết quả, vui lòng đối soát trước khi tạo lại",
        }
        return [View(f"Đơn {clean(data['order_code'])} {label[data['status']]}.")]
    if event == "admin.report":
        return [
            View(
                f"🛡 <b>{clean(data['operation'])}</b> · {clean(data['status'])}\nThành công {data['succeeded']}/{data['total']} · Lỗi {data['failed']}\n<code>{clean(data['job_id'])}</code>"
            )
        ]
    if event in ("admin.feedback", "admin.broadcast"):
        feedback = event == "admin.feedback"
        text = data["message" if feedback else "content"]
        prefix = (
            f"📩 Góp ý · {clean(data.get('sender_id', '—'))}" if feedback else "📢 <b>Thông báo</b>"
        )
        return [
            View(prefix + "\n\n" + escape(text[i : i + 1650])) for i in range(0, len(text), 1650)
        ]
    raise ValueError("Unknown event")


class Consumer:
    def __init__(self, frontend: Frontend):
        self.frontend = frontend
        self.core = frontend.flows.core
        self.journal = frontend.flows.journal
        self.cursor = ""

    async def deliver(self, event: str, frame: dict):
        uid = int(frame["recipient_id"])
        ident = frame["delivery_id"]
        result = {"attempt_id": frame["attempt_id"]}
        async with self.frontend.lock(uid):
            try:
                expires = frame.get("expires_at")
                if frame["schema_version"] != 1 or uid <= 0:
                    raise ValueError()
                offset = self.journal.offset(ident)
                views = render(event, frame["payload"], datetime.now(TZ), self.journal, uid)
                for index in range(offset, len(views)):
                    if index > offset:
                        await asyncio.sleep(1)
                    if expires and datetime.fromisoformat(expires) <= datetime.now(TZ):
                        return
                    await self.frontend.show(uid, views[index], silent=index > 0)
                    self.journal.record(ident, index + 1)
                if views:
                    result["status"] = "DELIVERED"
                    if event == "retention.requested":
                        result["delivered_at"] = datetime.fromtimestamp(
                            self.journal.sent_at(ident), TZ
                        ).isoformat()
                else:
                    result.update(
                        status="PERMANENT_FAILURE", error={"code": "NO_REMAINING_CLASSES"}
                    )
            except TelegramRetryAfter as exc:
                result.update(
                    status="RETRYABLE_FAILURE",
                    error={"code": "RATE_LIMITED", "retry_after": exc.retry_after},
                )
            except TelegramForbiddenError as exc:
                blocked = "blocked" in exc.message.casefold()
                result.update(
                    status="RETRYABLE_FAILURE"
                    if blocked and event == "retention.requested"
                    else "PERMANENT_FAILURE",
                    error={"code": "BOT_BLOCKED" if blocked else "RECIPIENT_UNREACHABLE"},
                )
            except (TelegramBadRequest, ValueError, KeyError):
                result.update(status="PERMANENT_FAILURE", error={"code": "INVALID_MESSAGE"})
            except Exception as exc:
                log.warning("telegram.delivery_failed %s", type(exc).__name__)
                result.update(status="RETRYABLE_FAILURE", error={"code": "SEND_FAILED"})
        for delay in (0, 1, 2):
            await asyncio.sleep(delay)
            try:
                await self.core.request(None, f"deliveries/{ident}/result", "PUT", result)
                return
            except Problem as exc:
                if exc.code in ("CONFLICT", "NOT_FOUND"):
                    return
        log.warning("telegram.ack_failed")

    async def safe_delivery(self, event, frame):
        try:
            await self.deliver(event, frame)
        except Exception as exc:
            log.warning("telegram.invalid_frame %s", type(exc).__name__)

    async def run(self):
        backoff = 1
        pending = set()
        try:
            while True:
                try:
                    headers = {"Last-Event-ID": self.cursor} if self.cursor else {}
                    async with aconnect_sse(
                        self.core.http, "GET", "events/stream", headers=headers, timeout=45
                    ) as source:
                        source.response.raise_for_status()
                        async for item in source.aiter_sse():
                            if not item.data or item.event in ("heartbeat", "stream.connected"):
                                continue
                            if len(pending) >= 16:
                                await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                            frame = item.json()
                            task = asyncio.create_task(self.safe_delivery(item.event, frame))
                            pending.add(task)
                            task.add_done_callback(pending.discard)
                            self.cursor = item.id
                            backoff = 1
                except Exception as exc:
                    log.warning("telegram.stream_retry %s", type(exc).__name__)
                await asyncio.sleep(uniform(1, backoff))
                backoff = min(30, backoff * 2)
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
