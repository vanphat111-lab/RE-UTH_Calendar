import asyncio
import logging
import os

import httpx
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from uth_telegram.client import Core, Journal
from uth_telegram.events import Consumer
from uth_telegram.flows import Flows
from uth_telegram.transport import Frontend


async def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING)
    token = os.environ["TELEGRAM_CORE_TOKEN"]
    if not token:
        raise ValueError("Missing TELEGRAM_CORE_TOKEN")
    bot = Bot(
        os.environ["TELEGRAM_BOT_TOKEN"],
        default=DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True),
    )
    journal = Journal(os.getenv("TELEGRAM_STATE", "telegram.sqlite3"))
    async with (
        bot.context(),
        httpx.AsyncClient(
            base_url=os.getenv("TELEGRAM_CORE_URL", "http://127.0.0.1:8080/v1/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=45,
            trust_env=False,
        ) as http,
    ):
        flows = Flows(Core(http), journal, os.getenv("TELEGRAM_DONATE", "false").lower() == "true")
        frontend = Frontend(bot, flows)
        await bot.set_my_commands(
            [
                BotCommand(command=name, description=description)
                for name, description in [
                    ("start", "Menu chính"),
                    ("login", "Liên kết tài khoản"),
                    ("feedback", "Góp ý"),
                    ("help", "Hướng dẫn"),
                    ("cancel", "Hủy thao tác"),
                ]
            ]
        )

        async def housekeeping():
            while True:
                await asyncio.sleep(3600)
                journal.prune()

        tasks = [asyncio.create_task(housekeeping())]
        if os.getenv("TELEGRAM_SSE", "false").lower() == "true":
            tasks.append(asyncio.create_task(Consumer(frontend).run()))
        try:
            await frontend.dispatcher.start_polling(
                bot, allowed_updates=["message", "callback_query"], close_bot_session=False
            )
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            journal.db.close()


if __name__ == "__main__":
    asyncio.run(main())
