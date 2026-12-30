"""Pure Telegram rendering shared by HTTP responses and SSE deliveries."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape, unescape
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
NAMES = {"course": "Course", "thnn": "THNN"}
HOSTS = {"course": "courses.ut.edu.vn", "thnn": "thnn.ut.edu.vn"}
type Row = list[tuple[str, str]]


@dataclass
class View:
    text: str
    keyboard: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None


def inline(*rows: Row) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=label, url=value)
                if value.startswith("https://")
                else InlineKeyboardButton(text=label, callback_data=value)
                for label, value in row
            ]
            for row in rows
            if row
        ]
    )


def menu(linked: bool, admin: bool, donate: bool) -> ReplyKeyboardMarkup:
    rows = (
        [
            ["📅 Lịch hôm nay", "⏭️ Lịch ngày mai"],
            ["🗓 Lịch học", "📚 Deadline"],
            ["🔔 Thông báo", "🔄 Đồng bộ lịch"],
            ["👤 Tài khoản", "⚙️ Tiện ích"],
        ]
        if linked
        else [
            ["🔑 Liên kết tài khoản UTH"],
            ["📖 Hướng dẫn", "📩 Góp ý"],
            ["🛠 Trạng thái"] + (["💰 Ủng hộ"] if donate else []),
        ]
    )
    if admin:
        rows.append(["🛡 Quản trị"])
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows], resize_keyboard=True
    )


def clean(value: str, limit=350) -> str:
    return escape(" ".join(value.split())[:limit])


def title(label: str, url: str | None, source: str | None = None) -> str:
    name = clean(label)
    try:
        parts = urlsplit(url or "")
        if (
            url
            and len(url) <= 2048
            and parts.scheme == "https"
            and parts.hostname
            and not parts.username
            and not any(c.isspace() for c in url)
            and (not source or parts.netloc == HOSTS[source])
        ):
            return f'<a href="{escape(url)}"><b>{name}</b></a>'
    except ValueError:
        pass
    return f"<b>{name}</b>"


def marked(body: str, done: bool, token: str, due: datetime, now: datetime) -> View:
    minutes = int((due - now).total_seconds() // 60)
    icon = (
        "✅"
        if done
        else "🛑"
        if minutes < 0
        else "🔴"
        if minutes < 1440
        else "🟠"
        if minutes < 2880
        else "⚪"
    )
    state = "✅ Đã hoàn thành" if done else "⬜ Chưa hoàn thành"
    button = "↩️ Đánh dấu chưa xong" if done else "✅ Đánh dấu hoàn thành"
    return View(f"{icon} {body}\n\n{state}", inline([(button, f"mark:{token}:{int(not done)}")]))


def deadlines(
    data: dict, start: date, days: int, now: datetime, register, manual=True
) -> list[View]:
    rows = []
    stats = []
    failures = 0
    for source, name in NAMES.items():
        if source not in data:
            continue
        result = data[source]
        if result["status"] != "SUCCESS":
            failures += 1
            stats.append(f"⚠️ {name} · Chưa lấy được dữ liệu")
            continue
        items = result["items"]
        stats.append(f"{name} · {len(items)} bài")
        rows.extend(
            (datetime.fromisoformat(item["due_at"]).astimezone(TZ), source, item) for item in items
        )
    done = sum(bool(item["completed"]) for _, _, item in rows)
    summary = [
        f"📚 <b>Deadline · {start:%d/%m} – {start + timedelta(days=days):%d/%m/%Y}</b>",
        *stats,
    ]
    if rows:
        summary.append(f"⬜ {len(rows) - done} chưa xong · ✅ {done} đã xong")
    elif not failures:
        summary.append("Bạn không có deadline trong khoảng này.")
    if failures:
        summary.append("Kết quả chưa đầy đủ.")
    summary.append(f"🕒 Cập nhật lúc {now:%H:%M}")
    controls = (
        inline(
            [
                ("📆 Tùy chỉnh", "range"),
                ("🔄 Tải lại", f"dead:{data.get('query_start', '')}:{days}"),
            ]
        )
        if manual
        else None
    )
    views = [View("\n".join(summary), controls)]
    for due, source, item in sorted(rows, key=lambda r: (r[0], r[1], str(r[2]["id"]))):
        link = title(item["title"], item.get("url"), source)
        course = clean(item.get("course_name") or "Chưa có tên môn")
        body = f"{link}\n📚 {course} · {NAMES[source]}\n\n⏰ Hạn nộp <b>{due:%d/%m/%Y · %H:%M}</b>\n💡 Nên xong trước {(due - timedelta(minutes=30)):%d/%m · %H:%M}"
        minutes = int((due - now).total_seconds() // 60)
        body += (
            f"\n⌛ Còn {minutes // 60} giờ {minutes % 60} phút"
            if minutes >= 0
            else "\n⌛ Đã quá hạn"
        )
        token = register(source, str(item["id"]), due)
        views.append(marked(body, item["completed"], token, due, now))
    return views


def lesson(item: dict) -> str:
    start, end = item.get("start_time"), item.get("end_time")
    label = (
        f"{start} – {end}"
        if start and end
        else f"Tiết {item.get('start_period') or '?'} – {item.get('end_period') or '?'}"
    )
    name = title(item["subject"], item.get("course_url"))
    if item.get("suspended"):
        label += " · 🛑 Tạm ngưng"
        name = f"<s>{name}</s>"
    place = " · ".join(clean(item[k], 70) for k in ("room", "campus") if item.get(k))
    w = item.get("weather")
    if w:
        place += f"  {clean(w['icon'], 8)} {w['temperature']:g}°C"
    return f"<b>{escape(label)}</b>\n{name}" + (f"\n📍 {place}" if place else "")


def _fits(text: str) -> bool:
    # Count the displayed text, excluding markup and link targets.
    visible = unescape(re.sub(r"<[^>]+>", "", text))
    return len(visible.encode("utf-16-le")) <= 7800 and len(text.encode()) <= 32000


def pages(blocks: list[str], keyboard=None) -> list[View]:
    output = []
    page = ""
    for block in blocks:
        candidate = f"{page}\n\n{block}" if page else block
        if page and not _fits(candidate):
            output.append(View(page))
            page = block
        else:
            page = candidate
    return [*output, View(page, keyboard)]


def _week_lesson(item: dict) -> str:
    label = item.get("start_time")
    if not label:
        start, end = item.get("start_period"), item.get("end_period")
        label = "Chưa có giờ học"
        if start and end:
            label = f"Tiết {start}" if start == end else f"Tiết {start}–{end}"
    name = title(item["subject"], item.get("course_url") or "https://courses.ut.edu.vn/")
    campus = clean(item.get("campus") or "N/A", 70)
    status = " (🛑 <b>Tạm ngưng</b>)" if item.get("suspended") else ""
    return f"   ╰ 📘 <code>{escape(label)}</code>: {name} ({campus}){status}"


def _week_blocks(days: list[dict], monday: date) -> list[str]:
    if not any(day["classes"] for day in days):
        return [f"🎉 Tuần từ {monday:%d/%m} bạn không có lịch học nào cả. Nghỉ ngơi nhé!"]

    header = (
        "📅 <b>LỊCH HỌC CẢ TUẦN</b>\n"
        f"<i>(Từ {monday:%d/%m} đến {monday + timedelta(days=6):%d/%m})</i>\n"
        "━━━━━━━━━━━━━━━━━━"
    )
    footer = "━━━━━━━━━━━━━━━━━━\n💡 <i>Chọn ngày bên dưới để xem phòng học và thời tiết.</i>"
    blocks = []
    for day in days:
        d = date.fromisoformat(day["date"])
        name = "Chủ Nhật" if d.weekday() == 6 else f"Thứ {d.weekday() + 2}"
        heading = f"📍 <b>{name} ({d:%d/%m/%Y}):</b>"
        lines = [_week_lesson(item) for item in day["classes"]] or ["   ╰ 🏝️ <i>Bạn được nghỉ</i>"]
        block = heading
        for line in lines:
            # Repeat the date if even a single day needs multiple messages.
            if not _fits(f"{header}\n\n{block}\n{line}\n\n{footer}"):
                blocks.append(block)
                block = heading
            block += "\n" + line
        blocks.append(block)
    blocks[0] = header + "\n\n" + blocks[0]
    blocks[-1] += "\n\n" + footer
    return blocks


def schedule(data: dict, now: datetime, auto=False) -> list[View]:
    week = "days" in data
    target = date.fromisoformat(data["start_date" if week else "date"])
    if week:
        blocks = _week_blocks(data["days"], target)
    else:
        items = data["classes"]
        if auto and target == now.date() and now.hour >= 12:
            items = [
                i for i in items if not i.get("end_time") or i["end_time"] > now.strftime("%H:%M")
            ]
            if not items:
                return []
        heading = f"📅 <b>{DAYS[target.weekday()]}, {target:%d/%m}</b>"
        heading += f" · {len(items)} buổi" if items else " · Không có lịch học"
        blocks = [heading, *(lesson(i) for i in items), f"🕒 Cập nhật lúc {now:%H:%M}"]
    kind, step = ("week", 7) if week else ("day", 1)
    nav = [
        ("◀ Trước", f"{kind}:{target - timedelta(days=step)}"),
        ("Sau ▶", f"{kind}:{target + timedelta(days=step)}"),
    ]
    options = [("📆 Chọn ngày", "date"), ("🔄 Tải lại", f"{kind}:{target}")]
    rows = [nav, options]
    if week:
        dates = [target + timedelta(days=i) for i in range(7)]
        buttons = [
            (f"{label} {d:%d/%m}", f"day:{d}")
            for label, d in zip(("T2", "T3", "T4", "T5", "T6", "T7", "CN"), dates, strict=True)
        ]
        rows = [buttons[:4], buttons[4:], nav, options]
    else:
        options.insert(0, ("🗓 Tuần", f"week:{target}"))
    if auto:
        rows = [[("📅 Xem chi tiết", f"day:{target}")]]
        if data.get("allow_mute") and target == now.date():
            rows.append([("🔕 Không nhắc lại hôm nay", f"mute:{target}")])
    return pages(blocks, inline(*rows))
