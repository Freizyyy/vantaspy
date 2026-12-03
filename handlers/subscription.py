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
from utils import nicepay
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


def _card_prices(config: Settings) -> list[tuple[str, str]] | None:
    if not config.nicepay_enabled:
        return None
    return [(code, label) for code, _, label in config.card_prices]


SYMBOLS = {"RUB": "₽", "USD": "$"}


def _amount_label(amount: float, currency: str) -> str:
    return f"{amount:g} {SYMBOLS.get(currency, currency)}"


@router.callback_query(F.data == "menu:subscription")
async def show_subscription(
    callback: CallbackQuery, db: Database, config: Settings, tz: tzinfo
) -> None:
    text, markup = await _subscription_view(db, callback.from_user.id, config, tz)
    await render(callback, text, markup)


@router.callback_query(F.data == "sub:choose")
async def choose_payment(callback: CallbackQuery, config: Settings, tz: tzinfo) -> None:
    await render(
        callback,
        fmt.payment_choice_text(
            config.price_stars,
            config.subscription_days,
            config.card_prices[0][2] if config.nicepay_enabled else None,
        ),
        inline.payment_methods_menu(config.price_stars, _card_prices(config)),
    )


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


@router.callback_query(F.data.startswith("sub:card"))
async def pay_by_card(callback: CallbackQuery, db: Database, config: Settings) -> None:
    if not config.nicepay_enabled:
        await callback.answer("Оплата картой пока не подключена", show_alert=True)
        return
    parts = callback.data.split(":")
    code = parts[2] if len(parts) > 2 else "rub"
    price = config.card_price(code)
    if price is None:
        await callback.answer("Этот способ оплаты недоступен", show_alert=True)
        return
    currency, amount, label = price
    user_id = callback.from_user.id
    order_id = nicepay.new_order_id(user_id)
    try:
        link_url, payment_id = await nicepay.create_payment(
            config, order_id, user_id, amount, currency
        )
    except nicepay.NicePayError as error:
        logger.warning("NicePay create failed: %s", error)
        message = str(error)
        minimum = nicepay.parse_minimum(message)
        if minimum is not None and minimum > amount:
            logger.warning(
                "NicePay принимает от %s %s, настроено %s — выставляю счёт на минимум",
                minimum,
                currency,
                amount,
            )
            order_id = nicepay.new_order_id(user_id)
            amount = minimum
            label = _amount_label(amount, currency)
            try:
                link_url, payment_id = await nicepay.create_payment(
                    config, order_id, user_id, amount, currency
                )
            except nicepay.NicePayError as retry_error:
                logger.warning("NicePay create failed again: %s", retry_error)
                text = str(retry_error)
                if text and len(text) <= 200:
                    await callback.answer(f"NicePay: {text}", show_alert=True)
                else:
                    await callback.answer(
                        "Не удалось создать платёж. Попробуйте позже или оплатите звёздами.",
                        show_alert=True,
                    )
                return
            await callback.message.answer(
                f"NicePay принимает от {label} — счёт выставлен на эту сумму."
            )
        else:
            if message and len(message) <= 200:
                await callback.answer(f"NicePay: {message}", show_alert=True)
            else:
                await callback.answer(
                    "Не удалось создать платёж. Попробуйте позже или оплатите звёздами.",
                    show_alert=True,
                )
            return
    await db.create_order(
        order_id,
        user_id,
        config.subscription_days,
        amount,
        currency,
        payment_id,
        link_url,
    )
    await callback.message.answer(
        fmt.card_payment_text(label, config.subscription_days, order_id),
        reply_markup=inline.card_payment_menu(link_url, order_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sub:check:"))
async def check_card_payment(
    callback: CallbackQuery, db: Database, config: Settings, tz: tzinfo
) -> None:
    order_id = callback.data.split(":", 2)[2]
    order = await db.get_order(order_id)
    if order is None or int(order["user_id"]) != callback.from_user.id:
        await callback.answer("Заказ не найден", show_alert=True)
        return
    if order["status"] == "paid":
        await callback.answer("Оплата уже зачтена", show_alert=True)
        return
    payment_id = order["payment_id"]
    if not payment_id:
        await callback.answer(
            "Платёж не подтверждён. Напишите в поддержку.", show_alert=True
        )
        return
    paid = await nicepay.check_payment(config, str(payment_id))
    if paid is None:
        await callback.answer(
            "Платёж пока не подтверждён. Если вы уже оплатили, напишите в поддержку.",
            show_alert=True,
        )
        return
    if not paid:
        await callback.answer(
            "Оплата ещё не поступила. Попробуйте через минуту.", show_alert=True
        )
        return
    if not await db.mark_order_paid(order_id):
        await callback.answer("Оплата уже зачтена", show_alert=True)
        return
    days = int(order["days"])
    expires_at = await db.extend_subscription(callback.from_user.id, days)
    await db.add_payment(
        callback.from_user.id, f"nicepay:{order_id}", 0, days
    )
    await callback.message.answer(
        fmt.payment_success_text(expires_at, tz),
        reply_markup=inline.back_menu(),
    )
    await callback.answer("Оплата получена")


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
