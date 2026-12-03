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
from utils.crypto import Cipher
from aiogram.types import BotCommand
from utils.ratelimit import RateLimitMiddleware
from utils.media_store import MediaStore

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
    secret = settings.data_key or settings.bot_token
    if not settings.data_key:
        logger.warning(
            "DATA_KEY не задан — поля базы шифруются ключом от BOT_TOKEN. "
            "Задайте отдельный DATA_KEY в .env."
        )
    db = Database(
        settings.db_path,
        cipher=Cipher(secret, legacy=settings.bot_token if settings.data_key else None),
    )
    await db.connect()
    migrated = await db.encrypt_legacy()
    if migrated:
        logger.info("Зашифровано старых сообщений: %s", migrated)
    moved = await db.reencrypt_legacy()
    if moved:
        logger.info("Перешифровано сообщений с ключа токена: %s", moved)

    me = await bot.me()
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Открыть меню"),
            BotCommand(command="id", description="Показать свой ID для поддержки"),
            BotCommand(command="keep", description="Сохранить сообщение в подключённом чате"),
        ]
    )

    dp = Dispatcher()
    dp["db"] = db
    dp["media"] = MediaStore(
        settings.media_dir, Cipher(secret), settings.media_max_mb * 1024 * 1024
    )
    dp["tz"] = ZoneInfo(settings.timezone)
    dp["bot_name"] = me.full_name or f"@{me.username}"
    dp["bot_username"] = me.username or ""
    dp["support_username"] = settings.support_username
    dp["config"] = settings
    logger.info("Цены: %s звёзд за %s дней", settings.price_stars, settings.subscription_days)
    limiter = RateLimitMiddleware(limit=20, window=10.0)
    dp.message.outer_middleware(limiter)
    dp.callback_query.outer_middleware(limiter)
    dp.business_message.outer_middleware(limiter)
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
