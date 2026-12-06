from __future__ import annotations

import logging
from datetime import tzinfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from config import Settings
from database.db import Database
from utils import formatting as fmt

logger = logging.getLogger(__name__)


async def award_referral(
    bot: Bot,
    db: Database,
    config: Settings,
    tz: tzinfo,
    invited_id: int,
) -> bool:
    """Начисляет бонус пригласившему, когда друг подключил бота и получил уведомление."""
    referrer_id = await db.pop_pending_referral(invited_id)
    if referrer_id is None or referrer_id == invited_id:
        return False
    if await db.get_user(referrer_id) is None:
        return False
    if not await db.register_referral(invited_id, referrer_id, config.referral_days):
        return False
    expires_at = await db.add_days(referrer_id, config.referral_days)
    try:
        await bot.send_message(
            referrer_id,
            fmt.referral_bonus_text(config.referral_days, expires_at, tz),
        )
    except TelegramAPIError:
        logger.info("Не удалось сообщить о бонусе пользователю %s", referrer_id)
    return True
