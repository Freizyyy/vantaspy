from __future__ import annotations

import asyncio
import logging
import time
from datetime import tzinfo

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError

from config import Settings
from database.db import Database
from keyboards import inline
from utils import formatting as fmt

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 30 * 60
WARN_DAYS = 3


async def _send(
    bot: Bot,
    db: Database,
    user_id: int,
    kind: str,
    expires_at: int,
    text: str,
    price_stars: int,
) -> None:
    try:
        await bot.send_message(
            user_id, text, reply_markup=inline.reminder_menu(price_stars)
        )
    except TelegramForbiddenError:
        logger.info("Напоминание %s: пользователь %s заблокировал бота", kind, user_id)
        await db.mark_reminder(user_id, kind, expires_at)
        return
    await db.mark_reminder(user_id, kind, expires_at)


async def send_due_reminders(
    bot: Bot, db: Database, config: Settings, tz: tzinfo
) -> None:
    now = int(time.time())
    for row in await db.expiring_subscriptions(WARN_DAYS):
        expires_at = int(row["expires_at"])
        days_left = max(1, (expires_at - now + 86399) // 86400)
        await _send(
            bot,
            db,
            int(row["user_id"]),
            "expiring",
            expires_at,
            fmt.reminder_expiring_text(
                days_left, expires_at, tz, config.price_stars, config.subscription_days
            ),
            config.price_stars,
        )
    for row in await db.expired_subscriptions():
        expires_at = int(row["expires_at"])
        await _send(
            bot,
            db,
            int(row["user_id"]),
            "expired",
            expires_at,
            fmt.reminder_expired_text(
                expires_at, tz, config.price_stars, config.subscription_days
            ),
            config.price_stars,
        )


async def reminders_loop(
    bot: Bot, db: Database, config: Settings, tz: tzinfo
) -> None:
    while True:
        try:
            await send_due_reminders(bot, db, config, tz)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Не удалось отправить напоминания", exc_info=True)
        await asyncio.sleep(CHECK_INTERVAL)
