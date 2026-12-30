"""Private chat navigation. Only short-lived prompts and confirmations live in memory."""

import asyncio
from datetime import date, datetime, timedelta
from functools import partial
from html import escape
from secrets import token_urlsafe
from urllib.parse import quote
from uuid import UUID

from aiogram.types import Message

from uth_telegram.client import Core, Journal, Problem
from uth_telegram.views import TZ, View, clean, deadlines, inline, marked, menu, schedule

ALIASES = {
    "/start": "home",
    "🏠 Menu chính": "home",
    "/help": "help",
    "📖 Hướng dẫn": "help",
    "/feedback": "feedback",
    "📩 Góp ý/Báo lỗi": "feedback",
    "📩 Góp ý": "feedback",
    "/login": "login",
    "🔑 Đăng ký": "login",
    "🔑 Liên kết tài khoản UTH": "login",
    "🏛️ Portal Menu": "schedule",
    "🗓 Lịch học": "schedule",
    "📅 Lịch hôm nay": "today",
    "⏭️ Lịch ngày mai": "tomorrow",
    "📆 Lịch ngày tùy chọn": "date",
    "📅 Lịch cả tuần": "week",
    "🗓️ Lịch tuần sau": "next",
    "📚 Course Menu": "dead",
    "📑 Quét deadline": "dead",
    "📚 Deadline": "dead",
    "🔍 Quét tùy chỉnh": "range",
    "🔔 Thông báo": "settings",
    "🔔 Bật tắt thông báo lịch": "settings",
    "📢 Bật tắt thông báo hằng tuần": "settings",
    "📅 Đồng bộ lịch": "calendar",
    "📅 ICS": "calendar",
    "🔄 Đồng bộ lịch": "calendar",
    "👤 Tài khoản": "account",
    "⚙️ Tiện ích": "tools",
    "🛠️ Kiểm tra hệ thống": "status",
    "🛠 Trạng thái": "status",
    "💰 Donate": "donate",
    "💰 Ủng hộ": "donate",
    "⚙️ Admin Panel": "admin",
    "🛡 Quản trị": "admin",
    "/cancel": "cancel",
}
ADMIN = {
    "scans/portal": "Quét lịch học",
    "scans/deadlines": "Quét deadline",
    "weather/refresh": "Cập nhật thời tiết",
    "retention/request-all": "Yêu cầu tất cả xác nhận lại",
    "retention/cleanup": "Dọn tài khoản quá hạn",
    "retention/maintenance": "Bảo trì retention",
}
CANCEL = inline([("✖ Hủy", "cancel")])
STATS = {
    "total": "Tổng",
    "registered": "Đã liên kết",
    "schedule_enabled": "Bật nhắc lịch",
    "deadline_enabled": "Bật deadline",
    "retention_pending": "Chờ xác nhận",
    "due": "Đến hạn",
    "awaiting_delivery": "Chờ gửi",
    "awaiting_confirmation": "Chờ phản hồi",
    "expired": "Quá hạn",
    "blocked": "Đã chặn",
    "failed": "Lỗi",
}
HELP = """📖 <b>Hướng dẫn</b>
/login để liên kết tài khoản UTH.
📅 Chọn hôm nay, ngày mai hoặc xem cả tuần.
📚 Deadline hiển thị Course và THNN theo hạn nộp. Chạm tiêu đề để mở bài. Đánh dấu hoàn thành chỉ thay đổi ghi chú cá nhân.
🔔 Cài đặt nhắc lịch độc lập với đồng bộ Calendar.
/feedback để góp ý · /cancel để hủy · /start mở menu."""


def flag(enabled):
    return "🟢 Bật" if enabled else "🔕 Tắt"


class Flows:
    def __init__(self, core: Core, journal: Journal, donate: bool):
        self.core = core
        self.journal = journal
        self.donate = donate
        self.states: dict[int, tuple[str, dict, asyncio.TimerHandle]] = {}

    def clear(self, uid: int):
        entry = self.states.pop(uid, None)
        if entry:
            entry[2].cancel()

    def wait(self, uid: int, step: str, **values):
        self.clear(uid)
        handle = asyncio.get_running_loop().call_later(120, self.clear, uid)
        self.states[uid] = step, values, handle

    def confirm(self, uid: int, prompt: str, action: str, **values) -> View:
        token = token_urlsafe(10)
        self.wait(uid, "confirm", token=token, action=action, **values)
        rows = [[("Xác nhận", "confirm:" + token), ("Hủy", "cancel")]]
        if action == "broadcast":
            rows.append([("Gửi thử cho tôi", "preview:" + token)])
        return View(prompt, inline(*rows))

    async def admin(self, uid: int) -> bool:
        try:
            await self.core.request(uid, "admin/stats")
        except Problem as exc:
            if exc.code == "FORBIDDEN":
                return False
            raise
        return True

    async def input(self, uid: int, msg: Message, step: str, values: dict) -> View:
        text = msg.text or ""
        call = partial(self.core.request, uid)
        if step in ("password", "apple_password"):
            self.clear(uid)
            try:
                await msg.delete()
            except Exception:
                return View(
                    "Hãy xóa tin chứa mật khẩu rồi bắt đầu lại. Chưa gửi thông tin tới Core."
                )
            if not text:
                return View("Mật khẩu trống. Vui lòng bắt đầu lại.")
            if step == "password":
                await call("account", "PUT", dict(username=values["username"], password=text))
                self.journal.clear_marks(uid)
                return View(
                    "✅ Đã liên kết tài khoản UTH.", menu(True, await self.admin(uid), self.donate)
                )
            await call(
                "calendar/connect/apple",
                "POST",
                dict(email=values["email"], app_specific_password=text),
            )
            return View("Đã kết nối iCloud.", inline([("Chọn lịch", "accounts")]))
        text = text.strip()
        if step == "username":
            if not text.isdecimal() or not 5 <= len(text) <= 32:
                return View("MSSV chưa hợp lệ. Nhập lại bằng chữ số nhé.", CANCEL)
            self.wait(uid, "password", username=text)
            return View("Nhập mật khẩu Portal. Bot sẽ xóa tin chứa mật khẩu ngay khi nhận.", CANCEL)
        if step == "email":
            if "@" not in text:
                return View("Nhập lại địa chỉ email iCloud.", CANCEL)
            self.wait(uid, "apple_password", email=text)
            return View("Nhập mật khẩu ứng dụng iCloud, không dùng mật khẩu Apple ID.", CANCEL)
        if step in ("feedback", "broadcast"):
            if not 1 <= len(text) <= 1600:
                return View("Nhập nội dung từ 1 đến 1.600 ký tự.", CANCEL)
            label = (
                "Gửi thông báo tới toàn bộ người dùng?"
                if step == "broadcast"
                else "Gửi góp ý tới quản trị viên?"
            )
            return self.confirm(uid, f"{label}\n\n{escape(text)}", step, content=text)
        if step == "amount":
            if not text.isdecimal() or len(text) > 10 or int(text) < 2000:
                return View("Nhập số tiền từ 2.000đ, chỉ dùng chữ số.", CANCEL)
            return self.confirm(
                uid, f"Tạo liên kết ủng hộ {int(text):,}đ?", "pay", amount=int(text)
            )
        raise Problem("EXPIRED")

    async def confirmed(self, uid: int, action: str, v: dict) -> View:
        call = partial(self.core.request, uid)
        if action == "login":
            self.wait(uid, "username")
            return View("Nhập MSSV của bạn trong 2 phút.", CANCEL)
        if action == "delete":
            await call("account", "DELETE", headers={"X-Account-Revision": v["revision"]})
            self.journal.clear_marks(uid)
            return View(
                "Đã xóa dữ liệu tài khoản.", menu(False, await self.admin(uid), self.donate)
            )
        if action == "feedback":
            await call("feedback", "POST", dict(message=v["content"]))
            return View("✅ Đã tiếp nhận góp ý. Cảm ơn bạn!")
        if action == "pay":
            data = await call("donations", "POST", dict(amount=v["amount"]))
            return View(
                f"💰 Ủng hộ {data['amount']:,}đ · Đơn {clean(data['order_code'])}",
                inline([("Thanh toán", data["payment_url"])]),
            )
        if action == "disconnect":
            await call("calendar", "DELETE")
            return View("Đã yêu cầu ngắt kết nối.", inline([("Kiểm tra tiến độ", "cleanup")]))
        if action == "forget":
            await call("retention/delete", "POST", dict(request_id=v["request"]))
            self.journal.clear_marks(uid)
            return View("Đã xóa dữ liệu tài khoản.")
        if action == "broadcast":
            data = await call("admin/broadcasts", "POST", dict(content=v["content"]))
        elif action in ADMIN:
            data = await call("admin/" + action, "POST")
        else:
            raise Problem("EXPIRED")
        return View(f"Đã xếp hàng. Mã tác vụ <code>{clean(data['job_id'])}</code>")

    async def handle(self, uid: int, msg: Message, action: str, callback: bool) -> list[View]:
        step, values, _ = self.states.get(uid, ("", {}, None))
        now = datetime.now(TZ)
        today = now.date()
        call = partial(self.core.request, uid)
        if action.startswith("preview:"):
            if (
                step != "confirm"
                or values["action"] != "broadcast"
                or action != "preview:" + values["token"]
            ):
                raise Problem("EXPIRED")
            await call("admin/stats")
            return [View("📢 <b>Thông báo</b>\n\n" + escape(values["content"]))]
        if action.startswith("confirm:"):
            if step != "confirm" or action != "confirm:" + values["token"]:
                raise Problem("EXPIRED")
            self.clear(uid)
            return [await self.confirmed(uid, values["action"], values)]
        if not callback and not action:
            if step in ("date", "range"):
                try:
                    parts = (msg.text or "").split()
                    d = datetime.strptime(parts[0], "%d/%m/%Y").date()
                    if step == "date" and len(parts) == 1:
                        action = f"day:{d}"
                    elif step == "range" and len(parts) == 2 and 1 <= int(parts[1]) <= 366:
                        action = f"dead:{d}:{int(parts[1])}"
                    else:
                        raise ValueError()
                except (ValueError, IndexError):
                    return [
                        View(
                            "Nhập lại theo mẫu 30/12/2026" + (" 7" if step == "range" else ""),
                            CANCEL,
                        )
                    ]
            elif step:
                return [await self.input(uid, msg, step, values)]
            else:
                return [View("Mở /start để chọn chức năng hoặc /help để xem hướng dẫn.")]
        if action.startswith("dest:"):
            token = action[5:]
            if step != "destination" or token not in values["options"]:
                raise Problem("EXPIRED")
            self.clear(uid)
            await call(
                "calendar/destinations/" + values["account"],
                "PUT",
                dict(calendar_id=values["options"][token]),
            )
            return [View("✅ Đã chọn lịch đích.", inline([("Đồng bộ lịch", "calendar")]))]
        self.clear(uid)
        if action in ("home", "cancel"):
            account = await call("account")
            text = (
                "Đã hủy."
                if action == "cancel"
                else "👋 <b>uthCalendar</b>\nChọn lịch học hoặc deadline bên dưới."
                if account["registered"]
                else "👋 Chào bạn! Dùng /login để liên kết tài khoản UTH."
            )
            return [View(text, menu(account["registered"], await self.admin(uid), self.donate))]
        if action == "help":
            return [View(HELP)]
        if action == "tools":
            return [
                View(
                    "⚙️ <b>Tiện ích</b>",
                    inline(
                        [("🛠 Trạng thái", "status"), ("📖 Hướng dẫn", "help")],
                        [("📩 Góp ý", "feedback")]
                        + ([("💰 Ủng hộ", "donate")] if self.donate else []),
                        [("Đóng", "close")],
                    ),
                )
            ]
        if action == "schedule":
            return [
                View(
                    "🗓 <b>Lịch học</b>",
                    inline(
                        [("Hôm nay", "today"), ("Ngày mai", "tomorrow")],
                        [("Tuần này", "week"), ("Tuần sau", "next")],
                        [("📆 Chọn ngày", "date"), ("Đóng", "close")],
                    ),
                )
            ]
        if action == "amount" and not self.donate:
            raise Problem("PAYOS_NOT_CONFIGURED")
        if action in ("date", "range", "feedback", "broadcast", "email", "amount"):
            if action == "broadcast":
                await call("admin/stats")
            prompts = {
                "date": "Nhập ngày theo mẫu 30/12/2026.",
                "range": "Nhập ngày bắt đầu và số ngày (1–366), ví dụ 30/12/2026 7.",
                "feedback": "Nhập góp ý hoặc mô tả lỗi. Không gửi mật khẩu.",
                "broadcast": "Nhập thông báo để xem trước khi gửi toàn bộ.",
                "email": "Nhập email iCloud.",
                "amount": "Nhập số tiền ủng hộ từ 2.000đ.",
            }
            self.wait(uid, action)
            return [View(prompts[action] + "\nBạn có 2 phút. Dùng /cancel để hủy.", CANCEL)]
        if action in ("today", "tomorrow", "week", "next"):
            d = today + timedelta(days={"tomorrow": 1, "next": 7}.get(action, 0))
            action = ("day:" if action in ("today", "tomorrow") else "week:") + str(d)
        if action.startswith(("day:", "week:")):
            kind, stamp = action.split(":")
            data = await call(f"schedules/{kind}?date={date.fromisoformat(stamp)}")
            return schedule(data, now)
        if action == "dead" or action.startswith("dead:"):
            _, start, count = action.split(":") if ":" in action else ("dead", "", "7")
            first = date.fromisoformat(start) if start else today
            days = int(count)
            data = await call(f"deadlines?days={days}" + (f"&start_date={first}" if start else ""))
            data["query_start"] = start
            return deadlines(data, first, days, now, partial(self.journal.register, uid))
        if action.startswith("mark:"):
            _, token, value = action.split(":")
            source, item, due = self.journal.lookup(uid, token)
            if item in (".", "..") or not msg.text or value not in ("0", "1"):
                raise Problem("EXPIRED")
            body = msg.html_text.split(" ", 1)[1].rsplit("\n\n", 1)[0]
            await call(
                f"deadlines/{source}/{quote(item, safe='')}", "PATCH", dict(completed=value == "1")
            )
            return [marked(body, value == "1", token, due, now)]
        if action == "settings" or action.startswith(("set:", "mute:", "mute_portal_date_")):
            path = "notifications/settings"
            if action.startswith("set:"):
                _, key, enabled = action.split(":")
                settings = await call(path, "PATCH", {key: enabled == "1"})
            elif action.startswith(("mute:", "mute_portal_date_")):
                stamp = action.removeprefix("mute:").removeprefix("mute_portal_date_")
                if stamp != str(today):
                    raise Problem("EXPIRED")
                await call("notifications/schedules/mute", "PUT", dict(date=stamp))
                return [
                    View(
                        "🔕 Đã tạm ngưng nhắc lịch hôm nay. Lịch ngày mai vẫn gửi lúc 19h nếu đang bật."
                    )
                ]
            else:
                settings = await call(path)
            a, b = settings["schedule_enabled"], settings["deadline_enabled"]
            muted = settings["schedule_muted_date"] == str(today)
            return [
                View(
                    f"🔔 <b>Thông báo</b>\nLịch học · {flag(a)} · 05h, 12h, 17h, 19h\nDeadline · {flag(b)} · Thứ Hai 19h\nTạm ngưng hôm nay · {'Có' if muted else 'Không'}",
                    inline(
                        [
                            (
                                ("Tắt" if a else "Bật") + " nhắc lịch",
                                f"set:schedule_enabled:{int(not a)}",
                            )
                        ],
                        [
                            (
                                ("Tắt" if b else "Bật") + " nhắc deadline",
                                f"set:deadline_enabled:{int(not b)}",
                            )
                        ],
                        [("🔕 Tạm ngưng hôm nay", f"mute:{today}")] if a and not muted else [],
                    ),
                )
            ]
        if action in ("account", "login", "delete"):
            account = await call("account")
            if not account["registered"]:
                self.wait(uid, "username")
                return [View("Nhập MSSV trong 2 phút.", CANCEL)]
            if action == "login":
                return [
                    self.confirm(
                        uid,
                        "Cùng MSSV sẽ cập nhật mật khẩu. Đổi MSSV sẽ xóa dữ liệu liên kết cũ và tạm dừng đồng bộ lịch. Tiếp tục?",
                        "login",
                    )
                ]
            if action == "delete":
                return [
                    self.confirm(
                        uid,
                        "Xóa dữ liệu tài khoản và tạm dừng Calendar? Muốn xóa sự kiện trên lịch đích, hãy ngắt Calendar trước. Thao tác không thể hoàn tác.",
                        "delete",
                        revision=account["updated_at"],
                    )
                ]
            prefs = await call("notifications/settings")
            try:
                info = await call("calendar")
                calendar_status = "Đã kết nối" if info["connected"] else "Chưa kết nối"
            except Problem:
                calendar_status = "Chưa kiểm tra được"
            return [
                View(
                    f"👤 <b>Đã liên kết UTH</b>\nLịch học · {flag(prefs['schedule_enabled'])}\nDeadline · {flag(prefs['deadline_enabled'])}\nCalendar · {calendar_status}",
                    inline(
                        [("Cập nhật mật khẩu / đổi tài khoản", "login")],
                        [("Thông báo", "settings"), ("Calendar", "calendar")],
                        [("🗑 Xóa tài khoản", "delete")],
                    ),
                )
            ]
        if action.startswith(("keep:", "forget:")):
            kind, request = action.split(":")
            if kind == "forget":
                return [
                    self.confirm(
                        uid, "Xác nhận xóa tài khoản và dữ liệu cá nhân?", "forget", request=request
                    )
                ]
            await call("retention/confirm", "POST", dict(request_id=request))
            return [View("✅ Đã xác nhận bạn vẫn sử dụng bot.")]
        if action == "status":
            data = await call("system/status")
            admin = await self.admin(uid)
            lines = ["🛠 <b>Kết nối hệ thống</b>"]
            names = {"portal": "Portal", "course": "Course", "thnn": "THNN"}
            if admin:
                names["database"] = "PostgreSQL"
            for key, name in names.items():
                item = data[key]
                label = "🟢 Hoạt động" if item["status"] == "AVAILABLE" else "🟠 Chưa kết nối được"
                lines.append(f"{name} · {label}" + (f" · {item['latency_ms']} ms" if admin else ""))
            return [
                View(
                    "\n".join(lines) + f"\n🕒 {now:%H:%M}", inline([("🔄 Kiểm tra lại", "status")])
                )
            ]
        if action == "donate" and self.donate:
            return [
                View(
                    "💰 Chọn số tiền ủng hộ",
                    inline(
                        *[
                            [(f"{n:,}đ", f"pay:{n}") for n in row]
                            for row in [(20000, 50000), (100000, 200000)]
                        ],
                        [("Số khác", "amount")],
                    ),
                )
            ]
        if action.startswith("pay:") and self.donate:
            amount = int(action[4:])
            return [self.confirm(uid, f"Tạo liên kết ủng hộ {amount:,}đ?", "pay", amount=amount)]
        if action in ("admin", "retention"):
            stats = await call("admin/stats" if action == "admin" else "admin/retention/stats")
            lines = [f"{STATS.get(k, k)} · {v}" for k, v in stats.items()]
            return [
                View(
                    "🛡 <b>Quản trị</b>\n" + "\n".join(lines),
                    inline(
                        [("📢 Broadcast", "broadcast"), ("Retention", "retention")],
                        *[
                            [(name, "job:" + k)]
                            for k, name in ADMIN.items()
                            if k.startswith("retention/") == (action == "retention")
                        ],
                        [("Quay lại", "admin")] if action == "retention" else [],
                    ),
                )
            ]
        if action.startswith("job:"):
            op = action[4:]
            return [self.confirm(uid, ADMIN[op] + "? Thao tác áp dụng cho toàn bộ client.", op)]
        return [await self.calendar(uid, action)]

    async def calendar(self, uid: int, action: str) -> View:
        call = partial(self.core.request, uid)
        if action == "calendar" or action.startswith("src:"):
            if action != "calendar":
                _, src, value = action.split(":")
                await call("calendar/sources", "PATCH", {src: value == "1"})
            data = await call("calendar")
            if data["delete_pending"]:
                return View("Đang dọn lịch.", inline([("Kiểm tra", "cleanup")]))
            controls = []
            for key, name in [("portal", "Lịch học"), ("deadline", "Deadline")]:
                enabled = data["sources"][key]
                controls.append([(f"{name} · {flag(enabled)}", f"src:{key}:{int(not enabled)}")])
            return View(
                "📅 <b>Đồng bộ lịch</b>\n"
                + ("Đã kết nối" if data["connected"] else "Chưa kết nối")
                + "\nChạm từng nguồn để bật hoặc tắt.",
                inline(
                    *controls,
                    [
                        ("Google", "oauth:google"),
                        ("Microsoft", "oauth:microsoft"),
                        ("iCloud", "email"),
                    ],
                    [("Chọn lịch đích", "accounts"), ("Đồng bộ ngay", "sync")],
                    [("Ngắt kết nối", "disconnect")],
                ),
            )
        if action in ("oauth:google", "oauth:microsoft"):
            data = await call("calendar/connect/" + action.split(":")[1], "POST")
            return View(
                "Mở trang cấp quyền rồi chọn lịch đích.",
                inline([("Cấp quyền", data["url"])], [("Chọn lịch", "accounts")]),
            )
        if action == "accounts":
            items = (await call("calendar/accounts"))["accounts"]
            return View(
                "Chọn tài khoản" if items else "Chưa có tài khoản Calendar.",
                inline(
                    *[
                        [
                            (
                                str(i.get("email") or i.get("provider") or i["id"])[:60],
                                "cal:" + str(UUID(i["id"])),
                            )
                        ]
                        for i in items
                    ],
                    [("Quay lại", "calendar")],
                ),
            )
        if action.startswith("cal:"):
            account = str(UUID(action[4:]))
            items = (await call(f"calendar/accounts/{account}/calendars"))["calendars"]
            options = {token_urlsafe(10): i for i in items}
            self.wait(
                uid,
                "destination",
                account=account,
                options={k: i["providerCalendarId"] for k, i in options.items()},
            )
            return View(
                "Chọn lịch đích" if items else "Chưa có lịch ghi được.",
                inline(
                    *[
                        [
                            (
                                ("✅ " if i.get("selected") else "")
                                + str(i.get("name") or i.get("summary") or i["providerCalendarId"])[
                                    :55
                                ],
                                "dest:" + k,
                            )
                        ]
                        for k, i in options.items()
                    ],
                    [("Quay lại", "accounts")],
                ),
            )
        if action == "sync":
            await call("calendar/sync", "POST")
            return View("Đã yêu cầu đồng bộ.", inline([("Quay lại", "calendar")]))
        if action == "disconnect":
            return self.confirm(
                uid, "Ngắt Calendar và xóa các sự kiện đã đồng bộ trên lịch đích?", "disconnect"
            )
        if action == "cleanup":
            data = await call("calendar/cleanup")
            return View(
                "Trạng thái dọn lịch · " + clean(data["status"]), inline([("Quay lại", "calendar")])
            )
        raise Problem("EXPIRED")
