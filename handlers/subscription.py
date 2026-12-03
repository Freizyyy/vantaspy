from __future__ import annotations

import logging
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


@router.message(F.text)
async def redeem_code(
    message: Message, db: Database, config: Settings, tz: tzinfo
) -> None:
    code = (message.text or "").strip()
    if not config.promo_code or code.upper() != config.promo_code.upper():
        return
    expires_at = await db.use_promo(message.from_user.id, config.subscription_days)
    if expires_at is None:
        await message.answer(fmt.promo_used_text())
        return
    await message.answer(fmt.promo_success_text(expires_at, tz))
