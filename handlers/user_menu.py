from __future__ import annotations

import re
from datetime import tzinfo

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import Settings
from database.db import Database
from keyboards import inline, reply
from utils import formatting as fmt
from utils.ui import (
    CONNECT_PHOTO,
    FAQ_PHOTO,
    SETTINGS_PHOTO,
    STATS_PHOTO,
    render,
    render_photo,
)

router = Router(name="user_menu")


class SaveCommand(StatesGroup):
    waiting = State()


TOGGLE_LABELS = {
    "notify_deleted": "Удаления",
    "notify_edited": "Правки",
    "log_own": "Мои сообщения",
}


async def _subscription(db: Database, user_id: int, config: Settings) -> dict:
    await db.ensure_subscription(user_id, config.trial_days)
    return await db.subscription_info(user_id)


async def _menu_view(
    db: Database, config: Settings, user_id: int, bot_name: str
) -> tuple[str, InlineKeyboardMarkup]:
    stats = await db.get_stats(user_id)
    info = await _subscription(db, user_id, config)
    connected = stats["connections"] > 0
    return (
        fmt.menu_text(bot_name, connected, stats, fmt.subscription_line(info)),
        inline.main_menu(connected, is_admin=user_id in config.admin_user_ids),
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    bot: Bot,
    db: Database,
    config: Settings,
    bot_name: str,
    tz: tzinfo,
) -> None:
    user = message.from_user
    if user is None:
        return
    parts = (message.text or "").split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""
    is_new = await db.get_user(user.id) is None
    await db.touch_user(user.id, user.username, user.full_name)
    await db.ensure_subscription(user.id, config.trial_days)
    if is_new and payload.lower().startswith("ref") and payload[3:].isdigit():
        await _award_referral(
            bot,
            db,
            config,
            tz,
            invited_id=user.id,
            referrer_id=int(payload[3:]),
        )
    text, markup = await _menu_view(db, config, user.id, bot_name)
    await message.answer(text, reply_markup=markup)
    if not await db.get_flag(f"kbd:{user.id}"):
        await db.set_flag(f"kbd:{user.id}")
        await message.answer("Меню всегда внизу 👇", reply_markup=reply.main_menu())


@router.message(F.text == reply.MAIN_MENU_BUTTON)
async def reply_main_menu(
    message: Message,
    db: Database,
    config: Settings,
    bot_name: str,
) -> None:
    user = message.from_user
    if user is None:
        return
    await db.touch_user(user.id, user.username, user.full_name)
    await db.ensure_subscription(user.id, config.trial_days)
    text, markup = await _menu_view(db, config, user.id, bot_name)
    await message.answer(text, reply_markup=markup)


async def _award_referral(
    bot: Bot,
    db: Database,
    config: Settings,
    tz: tzinfo,
    *,
    invited_id: int,
    referrer_id: int,
) -> None:
    if referrer_id == invited_id or await db.get_user(referrer_id) is None:
        return
    if not await db.register_referral(invited_id, referrer_id, config.referral_days):
        return
    expires_at = await db.add_days(referrer_id, config.referral_days)
    try:
        await bot.send_message(
            referrer_id,
            fmt.referral_bonus_text(config.referral_days, expires_at, tz),
        )
    except TelegramAPIError:
        pass


@router.message(Command("id"))
async def cmd_public_id(message: Message, db: Database) -> None:
    user = message.from_user
    if user is None:
        return
    public_id = await db.ensure_public_id(user.id)
    await message.answer(fmt.public_id_text(public_id))


@router.callback_query(F.data == "menu:main")
async def show_menu(
    callback: CallbackQuery, db: Database, config: Settings, bot_name: str
) -> None:
    user = callback.from_user
    await db.touch_user(user.id, user.username, user.full_name)
    await db.ensure_subscription(user.id, config.trial_days)
    text, markup = await _menu_view(db, config, user.id, bot_name)
    await render(callback, text, markup)


@router.callback_query(F.data == "menu:connect")
async def show_connect(
    callback: CallbackQuery, db: Database, bot_username: str
) -> None:
    connected = await db.active_connections(callback.from_user.id) > 0
    text = fmt.connect_text(bot_username, connected)
    markup = inline.connect_menu(bot_username)
    if CONNECT_PHOTO.exists():
        await render_photo(callback, CONNECT_PHOTO, text, markup)
    else:
        await render(callback, text, markup)


@router.callback_query(F.data == "menu:invite")
async def show_invite(
    callback: CallbackQuery, db: Database, bot_username: str, config: Settings
) -> None:
    invited = await db.count_referrals(callback.from_user.id)
    link = f"https://t.me/{bot_username}?start=ref{callback.from_user.id}"
    await render(
        callback,
        fmt.invite_text(link, invited, config.referral_days),
        inline.invite_menu(link),
    )


@router.callback_query(F.data == "menu:settings")
async def show_settings(callback: CallbackQuery, db: Database) -> None:
    settings = await db.get_settings(callback.from_user.id)
    text = fmt.settings_text(settings)
    markup = inline.settings_menu(settings)
    if SETTINGS_PHOTO.exists():
        await render_photo(callback, SETTINGS_PHOTO, text, markup)
    else:
        await render(callback, text, markup)


@router.callback_query(F.data == "menu:stats")
async def show_stats(callback: CallbackQuery, db: Database) -> None:
    stats = await db.get_stats(callback.from_user.id)
    text = fmt.stats_text(stats)
    markup = inline.back_menu()
    if STATS_PHOTO.exists():
        await render_photo(callback, STATS_PHOTO, text, markup)
    else:
        await render(callback, text, markup)


@router.callback_query(F.data == "menu:faq")
async def show_faq(
    callback: CallbackQuery, support_username: str, config: Settings
) -> None:
    support = support_username or "VantaSpyHelper"
    text = fmt.faq_text(
        support,
        config.price_stars,
        config.subscription_days,
        config.trial_days,
    )
    markup = inline.faq_menu(support)
    if FAQ_PHOTO.exists():
        await render_photo(callback, FAQ_PHOTO, text, markup)
    else:
        await render(callback, text, markup)


@router.callback_query(F.data.startswith("settings:toggle:"))
async def toggle_setting(callback: CallbackQuery, db: Database) -> None:
    column = (callback.data or "").rsplit(":", 1)[-1]
    if column not in TOGGLE_LABELS:
        await callback.answer()
        return
    user_id = callback.from_user.id
    enabled = await db.toggle_setting(user_id, column)
    settings = await db.get_settings(user_id)
    text = fmt.settings_text(settings)
    markup = inline.settings_menu(settings)
    if SETTINGS_PHOTO.exists():
        await render_photo(callback, SETTINGS_PHOTO, text, markup)
    else:
        await render(callback, text, markup)
    await callback.answer(
        f"{TOGGLE_LABELS[column]}: {'включено' if enabled else 'выключено'}"
    )


@router.callback_query(F.data == "settings:cmd")
async def ask_save_command(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    settings = await db.get_settings(callback.from_user.id)
    await state.set_state(SaveCommand.waiting)
    await render(
        callback,
        fmt.save_command_text(settings["save_command"]),
        inline.back_menu("menu:settings"),
    )
    await callback.answer()


@router.message(SaveCommand.waiting)
async def set_save_command(
    message: Message, state: FSMContext, db: Database, bot_name: str
) -> None:
    raw = (message.text or "").strip().lstrip("/").lower()
    if not re.fullmatch(r"[a-z0-9_]{2,20}", raw):
        await message.answer(
            "Нужно 2–20 символов: латиница, цифры, подчёркивание. Попробуйте ещё раз."
        )
        return
    await state.clear()
    await db.set_save_command(message.from_user.id, raw)
    settings = await db.get_settings(message.from_user.id)
    await message.answer(fmt.save_command_saved_text(raw))
    await message.answer(fmt.settings_text(settings), reply_markup=inline.settings_menu(settings))


@router.callback_query(F.data == "settings:clear")
async def confirm_clear(callback: CallbackQuery) -> None:
    await render(
        callback,
        "🧹 <b>Очистка истории</b>\n"
        "\n"
        "Будут удалены все сохранённые сообщения и сброшены счётчики удалений "
        "и правок.\n"
        "Переписки в самом Telegram не затрагиваются.\n"
        "\n"
        "<i>Действие необратимо.</i>",
        inline.clear_confirm_menu(),
    )


@router.callback_query(F.data == "settings:clear:confirm")
async def clear_history(callback: CallbackQuery, db: Database) -> None:
    removed = await db.clear_history(callback.from_user.id)
    await render(
        callback,
        fmt.history_cleared_text(removed),
        inline.back_menu("menu:settings"),
    )
