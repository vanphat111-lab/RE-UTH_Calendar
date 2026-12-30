import asyncio
import logging
from contextlib import suppress
from weakref import WeakValueDictionary

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
)

from uth_telegram.client import Problem
from uth_telegram.flows import ALIASES, Flows
from uth_telegram.views import View

log = logging.getLogger(__name__)


class Frontend:
    def __init__(self, bot: Bot, flows: Flows):
        self.bot = bot
        self.flows = flows
        self.locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
        self.inflight: set[tuple[int, str]] = set()
        self.dispatcher = Dispatcher(disable_fsm=True)
        self.dispatcher.message.register(self.message)
        self.dispatcher.callback_query.register(self.callback)

    def lock(self, uid: int) -> asyncio.Lock:
        return self.locks.setdefault(uid, asyncio.Lock())

    async def show(self, uid: int, view: View, *, edit: int | None = None, silent=False) -> int:
        if edit and not isinstance(view.keyboard, ReplyKeyboardMarkup):
            try:
                await self.bot.edit_message_text(
                    view.text, chat_id=uid, message_id=edit, reply_markup=view.keyboard
                )
                return edit
            except TelegramBadRequest as exc:
                if "not modified" in exc.message:
                    return edit
                if "not found" not in exc.message and "can't be edited" not in exc.message:
                    raise
        sent = await self.bot.send_message(
            uid, view.text, reply_markup=view.keyboard, disable_notification=silent
        )
        return sent.message_id

    async def message(self, msg: Message):
        if msg.chat.type != "private" or not msg.from_user or msg.from_user.id != msg.chat.id:
            return
        text = msg.text or ""
        command = text.split("@", 1)[0].split(" ", 1)[0] if text.startswith("/") else text
        await self.interact(msg, ALIASES.get(command, ""), False)

    async def callback(self, call: CallbackQuery):
        msg = call.message
        if (
            not isinstance(msg, Message)
            or msg.chat.type != "private"
            or msg.chat.id != call.from_user.id
        ):
            await call.answer("Chỉ dùng trong cuộc trò chuyện riêng của bạn.")
            return
        with suppress(TelegramAPIError):
            await call.answer()
        await self.interact(msg, call.data or "", True)

    async def interact(self, msg: Message, action: str, callback: bool):
        uid = msg.chat.id
        key = uid, action
        if action and key in self.inflight:
            return
        self.inflight.add(key)
        try:
            async with self.lock(uid):
                if action == "close":
                    self.flows.clear(uid)
                    with suppress(TelegramBadRequest):
                        await msg.delete()
                    return
                await self.respond(uid, msg, action, callback)
        except Exception as exc:
            log.warning("telegram.interaction_failed %s", type(exc).__name__)
        finally:
            self.inflight.discard(key)

    async def respond(self, uid: int, msg: Message, action: str, callback: bool):
        # Never overwrite deadline text, confirmations or an input prompt with a loading state.
        waiting = None
        task = asyncio.create_task(self.flows.handle(uid, msg, action, callback))
        try:
            if not (await asyncio.wait([task], timeout=0.8))[0]:
                with suppress(TelegramAPIError):
                    await self.bot.send_chat_action(uid, "typing")
                if not (await asyncio.wait([task], timeout=1.2))[0]:
                    label = (
                        "đang lấy deadline từ Course và THNN"
                        if action.startswith("dead")
                        else "đang xử lý yêu cầu"
                    )
                    with suppress(TelegramAPIError):
                        waiting = await self.show(uid, View(f"⏳ Bot {label}…"), silent=True)
                    if waiting and not (await asyncio.wait([task], timeout=4))[0]:
                        with suppress(TelegramAPIError):
                            await self.show(
                                uid,
                                View("⏳ Phản hồi lâu hơn bình thường. Bạn không cần bấm lại."),
                                edit=waiting,
                            )
            views = await task
        except Problem as exc:
            view = exc.view()
            if action.startswith(("day:", "week:", "dead:")) or action in (
                "today",
                "tomorrow",
                "week",
                "next",
                "dead",
                "status",
            ):
                if isinstance(view.keyboard, InlineKeyboardMarkup):
                    view.keyboard.inline_keyboard.insert(
                        0, [InlineKeyboardButton(text="🔄 Thử lại", callback_data=action)]
                    )
            views = [view]
            callback = False
        except Exception as exc:
            log.warning("telegram.flow_failed %s", type(exc).__name__)
            views = [View("Chưa hoàn tất yêu cầu. Vui lòng mở lại từ /start.")]
            callback = False
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        edit = msg.message_id if callback and not action.startswith("preview:") else waiting
        if isinstance(views[0].keyboard, ReplyKeyboardMarkup):
            if callback:
                with suppress(TelegramAPIError):
                    await self.bot.edit_message_reply_markup(
                        chat_id=uid, message_id=msg.message_id, reply_markup=None
                    )
            edit = None
        if waiting and waiting != edit:
            with suppress(TelegramAPIError):
                await self.bot.delete_message(uid, waiting)
        for index, view in enumerate(views):
            if index:
                await asyncio.sleep(1)
            for attempt in range(3):
                try:
                    await self.show(uid, view, edit=None if index else edit, silent=index > 0)
                    break
                except TelegramRetryAfter as exc:
                    if attempt == 2:
                        raise
                    await asyncio.sleep(exc.retry_after)
