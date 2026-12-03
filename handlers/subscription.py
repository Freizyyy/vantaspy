from __future__ import annotations

import logging
import re
import time
from datetime import tzinfo

from aiogram import Bot, F, Router
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from config import Settings
from database.db import Database
from keyboards import inline
from utils import formatting as fmt
from utils.ui import render

router = Router(name="subscription")
logger = logging.getLogger(__name__)


async def _subscription_view(
    db: Database, user_id: int, config: Settings, tz: tzinfo
) -> tuple[str, InlineKeyboardMarkup]:
    await db.ensure_subscription(user_id, config.trial_days)
    info = await db.subscription_info(user_id)
    return (
        fmt.subscription_text(info, tz, config.price_stars, config.subscription_days),
        inline.subscription_menu(
            bool(info["active"]),
            config.price_stars,
            config.subscription_days,
        ),
    )


@router.callback_query(F.data == "menu:subscription")
async def show_subscription(
    callback: CallbackQuery, db: Database, config: Settings, tz: tzinfo
) -> None:
    text, markup = await _subscription_view(db, callback.from_user.id, config, tz)
    await render(callback, text, markup)


@router.callback_query(F.data == "sub:pay")
async def pay(callback: CallbackQuery, bot: Bot, config: Settings) -> None:
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"VantaSpy · {config.subscription_days} дней",
        description="Уведомления об удалённых и изменённых сообщениях на месяц.",
        payload="vantaspy:month",
        provider_token="",
        currency="XTR",
        prices=[
            LabeledPrice(
                label=f"Подписка на {config.subscription_days} дней",
                amount=config.price_stars,
            )
        ],
    )
    await callback.answer()


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_payment(
    message: Message, db: Database, config: Settings, tz: tzinfo
) -> None:
    payment = message.successful_payment
    user_id = message.from_user.id
    expires_at = await db.extend_subscription(user_id, config.subscription_days)
    await db.add_payment(
        user_id,
        payment.telegram_payment_charge_id,
        payment.total_amount,
        config.subscription_days,
    )
    await message.answer(fmt.payment_success_text(expires_at, tz))


PROMO_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-_]{5,31}$")
PROMO_WINDOW = 600
PROMO_LIMIT = 5
_promo_attempts: dict[int, list[float]] = {}


def _promo_allowed(user_id: int) -> bool:
    now = time.monotonic()
    attempts = [t for t in _promo_attempts.get(user_id, []) if now - t < PROMO_WINDOW]
    if len(attempts) >= PROMO_LIMIT:
        _promo_attempts[user_id] = attempts
        return False
    attempts.append(now)
    _promo_attempts[user_id] = attempts
    return True


@router.message(F.text)
async def redeem_code(
    message: Message, db: Database, config: Settings, tz: tzinfo
) -> None:
    code = (message.text or "").strip().upper()
    if not PROMO_CODE_RE.match(code):
        return
    user_id = message.from_user.id
    if not _promo_allowed(user_id):
        return
    status, expires_at = await db.redeem_promo(user_id, code)
    if status == "invalid":
        await message.answer("Промокод не найден или уже не действует.")
        return
    if status == "used":
        await message.answer(fmt.promo_used_text())
        return
    if status == "exhausted":
        await message.answer("Промокод уже закончился.")
        return
    if expires_at is not None:
        await message.answer(fmt.promo_success_text(expires_at, tz))
