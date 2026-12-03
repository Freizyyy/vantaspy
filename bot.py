from __future__ import annotations

import asyncio
import logging
import os
import sys
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from pydantic import ValidationError

from config import get_settings
from database.db import Database
from handlers import admin, business, subscription, user_menu
from utils import reminders

logger = logging.getLogger("bot")


async def main() -> None:
    try:
        settings = get_settings()
    except ValidationError:
        logging.critical(
            "Не задан BOT_TOKEN. Скопируйте .env.example в .env и укажите токен из BotFather."
        )
        sys.exit(1)

    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    bot = Bot(
        token=settings.bot_token,
        session=AiohttpSession(proxy=proxy) if proxy else None,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    db = Database(settings.db_path)
    await db.connect()

    me = await bot.me()

    dp = Dispatcher()
    dp["db"] = db
    dp["tz"] = ZoneInfo(settings.timezone)
    dp["bot_name"] = me.full_name or f"@{me.username}"
    dp["bot_username"] = me.username or ""
    dp["support_username"] = settings.support_username
    dp["config"] = settings
    logger.info(
        "Цены: %s звёзд, карта %s, NicePay %s",
        settings.price_stars,
        ", ".join(label for _, _, label in settings.card_prices) or "выключена",
        "включён" if settings.nicepay_enabled else "выключен",
    )
    dp.include_router(user_menu.router)
    dp.include_router(admin.router)
    dp.include_router(subscription.router)
    dp.include_router(business.router)

    logger.info("Бот @%s запущен", me.username)
    reminder_task = asyncio.create_task(
        reminders.reminders_loop(bot, db, settings, dp["tz"])
    )
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
        )
    finally:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass
        await db.close()
        await bot.session.close()
        logger.info("Бот остановлен")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
