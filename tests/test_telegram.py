import asyncio
import json
from datetime import datetime
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import InlineKeyboardMarkup, Message, Update

from uth_telegram.client import Core, Journal, Problem
from uth_telegram.events import Consumer, render
from uth_telegram.flows import Flows
from uth_telegram.transport import Frontend
from uth_telegram.views import TZ, deadlines, schedule

NOW = datetime(2026, 12, 30, 12, tzinfo=TZ)
DAY = "2026-12-30"
COURSE = dict(
    id="17",
    title="SQL <b> & code",
    due_at=DAY + "T23:59:00+07:00",
    url="https://courses.ut.edu.vn/mod/assign/view.php?id=1",
    course_name="Toán",
    completed=False,
)
THNN = dict(
    COURSE,
    title="Quiz",
    due_at=DAY + "T17:30:00+07:00",
    url="https://thnn.ut.edu.vn/mod/quiz/view.php?id=17",
    completed=True,
)
PAIR = dict(
    course=dict(status="SUCCESS", items=[COURSE]), thnn=dict(status="SUCCESS", items=[THNN])
)
FRAME = dict(
    schema_version=1,
    delivery_id="d1",
    attempt_id="a1",
    recipient_id="42",
    payload=dict(start_date=DAY, days=7, **PAIR),
)


def message(text="hi", **fields):
    return Message.model_validate(
        dict(
            message_id=7,
            chat=dict(id=42, type="private"),
            date=123,
            text=text,
            **{"from": dict(id=42, is_bot=False, first_name="Test")},
            **fields,
        )
    )


def button(view):
    return view.keyboard.inline_keyboard[0][0].callback_data


@pytest_asyncio.fixture
async def env(tmp_path):
    journal = Journal(str(tmp_path / "state"))
    bot = AsyncMock()
    bot.send_message.return_value = SimpleNamespace(message_id=12)
    core = AsyncMock()
    front = Frontend(bot, Flows(core, journal, True))
    yield front, core, bot
    journal.db.close()


@pytest.mark.asyncio
async def test_manual_sorted_one_button_and_silent(env):
    front, core, bot = env
    core.request.return_value = dict(PAIR)
    await front.message(message("📚 Deadline"))
    calls = bot.send_message.await_args_list
    assert len(calls) == 3
    assert [c.kwargs["disable_notification"] for c in calls] == [False, True, True]
    assert "Quiz" in calls[1].args[1] and "SQL &lt;b&gt; &amp;" in calls[2].args[1]
    assert "23:59" in calls[2].args[1] and "23:29" in calls[2].args[1]
    for c, source in zip(calls[1:], ("thnn", "course"), strict=True):
        keys = c.kwargs["reply_markup"].inline_keyboard
        assert len(keys) == len(keys[0]) == 1 and keys[0][0].url is None
        data = keys[0][0].callback_data
        assert len(data.encode()) <= 64
        assert front.flows.journal.lookup(42, data.split(":")[1])[:2] == (source, "17")
    bot.send_chat_action.assert_not_called()


@pytest.mark.asyncio
async def test_mark_preserves_title_and_scopes(env):
    front, core, bot = env
    token = front.flows.journal.register(42, "thnn", "17", NOW)
    msg = message(
        "🔴 Quiz\n📚 Môn\n\n⬜ Chưa hoàn thành",
        entities=[dict(type="text_link", offset=3, length=4, url=THNN["url"])],
    )
    callback = SimpleNamespace(
        message=msg, from_user=msg.from_user, data=f"mark:{token}:1", answer=AsyncMock()
    )
    await front.callback(callback)
    callback.answer.assert_awaited_once()
    core.request.assert_awaited_once_with(42, "deadlines/thnn/17", "PATCH", dict(completed=True))
    assert THNN["url"] in bot.edit_message_text.await_args.args[0]
    assert "Đã hoàn thành" in bot.edit_message_text.await_args.args[0]
    assert (
        bot.edit_message_text.await_args.kwargs["reply_markup"]
        .inline_keyboard[0][0]
        .callback_data.endswith(":0")
    )
    bot.send_message.assert_not_called()
    with pytest.raises(Problem):
        front.flows.journal.lookup(43, token)


def test_deadlines_empty_partial_and_legacy():
    journal = Journal(":memory:")
    empty = dict(status="SUCCESS", items=[])
    failure = dict(status="ERROR", error={"code": "THNN_TIMEOUT"})

    def show(pair):
        return deadlines(pair, NOW.date(), 7, NOW, partial(journal.register, 42))

    assert "không có deadline" in show(dict(course=empty, thnn=empty))[0].text
    missing = show(dict(course=empty, thnn=failure))[0].text
    assert "không có deadline" not in missing and "THNN" in missing
    old = render(
        "deadline.reminder",
        dict(source="course", items=[THNN], start_date=DAY, days=7),
        NOW,
        journal,
        42,
    )
    assert "href=" not in old[1].text and len(old) == 2
    journal.db.close()


def test_day_filter():
    day: dict = dict(
        date=DAY,
        classes=[dict(subject="Sáng", start_time="07:00", end_time="11:59")],
        allow_mute=True,
    )
    assert not schedule(day, NOW, True)
    assert "Sáng" in schedule(day, NOW)[0].text
    day["classes"].append(
        dict(subject="Chiều", start_time="13:00", end_time="15:00", suspended=True)
    )
    view = schedule(day, NOW, True)[0]
    assert "Tạm ngưng" in view.text and "Sáng" not in view.text
    assert isinstance(view.keyboard, InlineKeyboardMarkup)
    assert view.keyboard.inline_keyboard[-1][0].callback_data == f"mute:{DAY}"


@pytest.mark.asyncio
async def test_restart_mid_delivery(env, tmp_path):
    front, core, bot = env
    consumer = Consumer(front)
    sent = SimpleNamespace(message_id=1)
    bot.send_message.side_effect = [
        sent,
        sent,
        TelegramRetryAfter(
            method=SendMessage(chat_id=42, text="x"), message="limited", retry_after=12
        ),
    ]
    with patch("uth_telegram.events.asyncio.sleep", new=AsyncMock()):
        await consumer.deliver("deadline.reminder", FRAME)
    ack = core.request.await_args.args[-1]
    assert ack["status"] == "RETRYABLE_FAILURE" and ack["error"]["retry_after"] == 12
    front.flows.journal.db.close()
    front.flows.journal = Journal(str(tmp_path / "state"))
    bot.send_message.reset_mock(side_effect=True)
    consumer = Consumer(front)
    await consumer.deliver("deadline.reminder", dict(FRAME, attempt_id="a2"))
    assert "SQL" in bot.send_message.await_args.args[1]
    assert bot.send_message.await_args.kwargs["disable_notification"]
    await consumer.deliver("deadline.reminder", dict(FRAME, attempt_id="a3"))
    bot.send_message.assert_awaited_once()
    assert core.request.await_args.args[-1]["status"] == "DELIVERED"


@pytest.mark.asyncio
async def test_blocked_retention(env):
    front, core, bot = env
    bot.send_message.side_effect = TelegramForbiddenError(
        method=SendMessage(chat_id=42, text="x"), message="bot was blocked by the user"
    )
    await Consumer(front).deliver("retention.requested", dict(FRAME, payload={"request_id": "123"}))
    ack = core.request.await_args.args[-1]
    assert ack["status"] == "RETRYABLE_FAILURE" and ack["error"]["code"] == "BOT_BLOCKED"


@pytest.mark.asyncio
async def test_confirm_once_and_cancel(env):
    front, core, bot = env
    flow = front.flows
    core.request.return_value = {"registered": True, "updated_at": "revision"}
    (prompt,) = await flow.handle(42, message(), "delete", True)
    assert core.request.await_count == 1
    await flow.handle(42, message(), button(prompt), True)
    assert core.request.await_args_list[1].kwargs["headers"] == {"X-Account-Revision": "revision"}
    with pytest.raises(Problem):
        await flow.handle(42, message(), button(prompt), True)
    await flow.handle(42, message(), "feedback", False)
    await flow.handle(42, message(), "cancel", False)
    assert not flow.states


@pytest.mark.asyncio
async def test_polling_dispatch_and_secret_removal(env):
    front, core, _ = env
    calls = []

    async def api(bot, method, **kwargs):
        calls.append(method)
        return message() if isinstance(method, SendMessage) else True

    core.request.return_value = {"registered": False}
    async with Bot(
        "123456:test",
        default=DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True),
    ).context() as bot:
        front.bot = bot
        with patch.object(bot.session, "make_request", new=api):
            for i, text in enumerate(["/login", "00123", "test-password"]):
                await front.dispatcher.feed_update(bot, Update(update_id=i, message=message(text)))
    assert [m.__api_method__ for m in calls] == [
        "sendMessage",
        "sendMessage",
        "deleteMessage",
        "sendMessage",
    ]
    assert core.request.await_args_list[1].args[2] == "PUT"
    assert not front.flows.states


@pytest.mark.asyncio
async def test_core_http_contract():
    async def handler(req):
        assert req.headers["X-End-User-Id"] == "42"
        assert req.url.path == "/v1/deadlines/course/17"
        assert json.loads(req.content) == {"completed": True}
        return httpx.Response(429, json={"code": "RATE_LIMITED"}, headers={"Retry-After": "30"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://test/v1/"
    ) as http:
        with pytest.raises(Problem) as result:
            await Core(http).request(42, "deadlines/course/17", "PATCH", dict(completed=True))
    assert "30 giây" in result.value.view().text


@pytest.mark.asyncio
async def test_inflight_only(env):
    front, core, bot = env

    async def read(*args):
        await asyncio.sleep(0.01)
        return {"date": DAY, "classes": []}

    core.request.side_effect = read
    await asyncio.gather(*(front.message(message("📅 Lịch hôm nay")) for _ in range(2)))
    core.request.assert_awaited_once()
    await front.message(message("📅 Lịch hôm nay"))
    assert core.request.await_count == 2


@pytest.mark.asyncio
async def test_stream_recovers_and_acks_after_last_message(tmp_path):
    connected = 0
    acknowledged = asyncio.Event()
    bot = AsyncMock()
    bot.send_message.return_value = SimpleNamespace(message_id=1)
    journal = Journal(str(tmp_path / "sse.sqlite3"))
    requests = []

    async def handler(req):
        nonlocal connected
        if req.url.path.endswith("/stream"):
            connected += 1
            if connected == 1:
                return httpx.Response(503)
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=f"id: 44\nevent: deadline.reminder\ndata: {json.dumps(FRAME)}\n\n",
            )
        requests.append((req.url.path, json.loads(req.content), bot.send_message.await_count))
        acknowledged.set()
        return httpx.Response(204)

    async with httpx.AsyncClient(
        base_url="http://test/v1/", transport=httpx.MockTransport(handler)
    ) as http:
        consumer = Consumer(Frontend(bot, Flows(Core(http), journal, False)))
        job = asyncio.create_task(consumer.run())
        try:
            await asyncio.wait_for(acknowledged.wait(), 7)
            assert requests[0][0] == "/v1/deliveries/d1/result"
            assert requests[0][1] == {"attempt_id": "a1", "status": "DELIVERED"}
            assert requests[0][2] == 3
            assert consumer.cursor == "44"
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            journal.db.close()


@pytest.mark.asyncio
async def test_stateful_settings_and_broadcast(env):
    front, core, bot = env
    flow = front.flows
    core.request.return_value = dict(
        schedule_enabled=True, deadline_enabled=False, schedule_muted_date=None
    )
    (first,) = await flow.handle(42, message(), "settings", False)
    await flow.handle(42, message(), button(first), True)
    core.request.assert_awaited_with(
        42, "notifications/settings", "PATCH", {"schedule_enabled": False}
    )
    await flow.handle(42, message(), "broadcast", True)
    (prompt,) = await flow.handle(42, message("<test>"), "", False)
    assert "&lt;test&gt;" in prompt.text
    (preview,) = await flow.handle(
        42, message(), button(prompt).replace("confirm:", "preview:"), True
    )
    assert "📢" in preview.text
    core.request.assert_awaited_with(42, "admin/stats")
    core.request.return_value = {"job_id": "123"}
    await flow.handle(42, message(), button(prompt), True)
    core.request.assert_awaited_with(42, "admin/broadcasts", "POST", {"content": "<test>"})


@pytest.mark.asyncio
async def test_slow_response_edits_waiting_message(env):
    front, core, bot = env

    async def respond(*args):
        await asyncio.sleep(2.15)
        return {"date": DAY, "classes": []}

    core.request.side_effect = respond
    await front.message(message("📅 Lịch hôm nay"))
    bot.send_chat_action.assert_awaited_once()
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["disable_notification"]
    assert bot.edit_message_text.await_args.kwargs["message_id"] == 12
    bot.delete_message.assert_not_called()


@pytest.mark.asyncio
async def test_lost_retention_ack_preserves_original_time(env):
    front, core, bot = env
    consumer = Consumer(front)
    data = dict(FRAME, payload={"request_id": "123"})
    await consumer.deliver("retention.requested", data)
    stamp = core.request.await_args.args[-1]["delivered_at"]
    await consumer.deliver("retention.requested", dict(data, attempt_id="a2"))
    assert core.request.await_args.args[-1]["delivered_at"] == stamp
    bot.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_calendar_destinations_and_donation(env):
    front, core, bot = env
    flow = front.flows
    account = "00000000-0000-0000-0000-000000000001"
    calendar_id = "lengthy/" * 100
    core.request.return_value = {"calendars": [{"providerCalendarId": calendar_id, "name": "test"}]}
    (prompt,) = await flow.handle(42, message(), "cal:" + account, True)
    assert len(button(prompt)) < 64
    await flow.handle(42, message(), button(prompt), True)
    core.request.assert_awaited_with(
        42, "calendar/destinations/" + account, "PUT", dict(calendar_id=calendar_id)
    )
    core.request.return_value = {
        "amount": 20000,
        "payment_url": "https://example.test/pay",
        "order_code": "42",
    }
    (confirm,) = await flow.handle(42, message(), "pay:20000", True)
    await flow.handle(42, message(), button(confirm), True)
    core.request.assert_awaited_with(42, "donations", "POST", dict(amount=20000))
    with pytest.raises(Problem):
        await flow.handle(42, message(), button(confirm), True)


def test_week_keeps_sunday_with_lessons_despite_long_links():
    item = dict(
        subject="SQL & C",
        start_time="20:10",
        end_time="22:40",
        campus="CS1",
        room="B201",
        course_url="https://courses.ut.edu.vn/" + "a" * 1000,
    )
    days = [
        dict(date=f"2027-01-{i:02}", classes=[] if i in (8, 9) else [item]) for i in range(4, 11)
    ]
    (view,) = schedule(dict(start_date="2027-01-04", days=days), NOW)
    assert "LỊCH HỌC CẢ TUẦN" in view.text and "Từ 04/01 đến 10/01" in view.text
    assert view.text.count("Bạn được nghỉ") == 2
    assert "Chủ Nhật (10/01/2027):</b>\n   ╰ 📘 <code>20:10</code>" in view.text
    assert view.text.count(item["course_url"]) == 5
    assert "SQL &amp; C</b></a> (CS1)" in view.text
    assert "B201" not in view.text and "22:40" not in view.text
    assert isinstance(view.keyboard, InlineKeyboardMarkup)
    assert view.keyboard.inline_keyboard[-2][1].callback_data == "week:2027-01-11"


def test_week_empty_and_oversized_day():
    classes = []
    week = dict(start_date="2027-01-04", days=[dict(date="2027-01-10", classes=classes)])
    assert "không có lịch học nào cả" in schedule(week, NOW)[0].text
    classes.extend(
        dict(subject="X" * 330, start_period=2, end_period=4, suspended=True) for _ in range(20)
    )
    views = schedule(week, NOW)
    assert len(views) > 1
    assert sum(v.text.count("Tạm ngưng") for v in views) == 20
    for view in views:
        assert "Chủ Nhật (10/01/2027):</b>\n   ╰ 📘 <code>Tiết 2–4</code>" in view.text
    assert "Chọn ngày bên dưới" in views[-1].text and views[-1].keyboard


@pytest.mark.asyncio
async def test_pick_day_and_return_to_week_in_place(env):
    front, core, bot = env
    dates = [
        "2026-12-28",
        "2026-12-29",
        DAY,
        "2026-12-31",
        "2027-01-01",
        "2027-01-02",
        "2027-01-03",
    ]
    week = dict(start_date=dates[0], days=[dict(date=d, classes=[]) for d in dates])
    core.request.side_effect = [week, week["days"][-1], week]
    msg = message()

    async def click(action):
        await front.interact(msg, action, True)
        edit = bot.edit_message_text.await_args.kwargs
        assert edit["message_id"] == msg.message_id
        rows = edit["reply_markup"].inline_keyboard
        assert all(not key.url and "Portal" not in key.text for row in rows for key in row)
        return rows

    rows = await click("week:" + DAY)
    assert [key.callback_data for row in rows[:2] for key in row] == ["day:" + d for d in dates]
    sunday = rows[1][-1]
    assert sunday.text == "CN 03/01"
    detail = await click(sunday.callback_data)
    core.request.assert_awaited_with(42, "schedules/day?date=2027-01-03")
    assert await click(detail[1][0].callback_data) == rows
    core.request.assert_awaited_with(42, "schedules/week?date=2027-01-03")
    bot.send_message.assert_not_awaited()
