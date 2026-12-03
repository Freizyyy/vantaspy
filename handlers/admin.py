from __future__ import annotations

import secrets
from datetime import datetime, tzinfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import Settings
from database.db import Database
from keyboards import inline
from utils import formatting as fmt

router = Router(name="admin")

MAX_GRANT_DAYS = 3650


class FindUser(StatesGroup):
    waiting_id = State()


class GrantUser(StatesGroup):
    waiting_id = State()
    waiting_days = State()


def _is_admin(user_id: int | None, config: Settings) -> bool:
    return user_id is not None and user_id in config.admin_user_ids


def _normalize(raw: str) -> str:
    return raw.strip().upper().replace(" ", "")


async def _card(db: Database, public_id: str, tz: tzinfo) -> str | None:
    row = await db.user_by_public_id(public_id)
    if row is None:
        return None
    user_id = int(row["user_id"])
    return fmt.admin_user_text(
        row,
        await db.subscription_info(user_id),
        await db.active_connections(user_id),
        await db.count_messages(user_id),
        tz,
    )


async def _panel_text(db: Database) -> str:
    return fmt.admin_panel_text(await db.users_summary())


async def _render_panel(callback: CallbackQuery, db: Database) -> None:
    text = await _panel_text(db)
    try:
        await callback.message.edit_text(text, reply_markup=inline.admin_panel_menu())
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            await callback.message.answer(text, reply_markup=inline.admin_panel_menu())
    await callback.answer()


@router.callback_query(F.data == "menu:admin")
async def open_admin(
    callback: CallbackQuery, db: Database, config: Settings
) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    await _render_panel(callback, db)


@router.callback_query(F.data == "admin:refresh")
async def refresh_admin(
    callback: CallbackQuery, db: Database, config: Settings
) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    await _render_panel(callback, db)


@router.callback_query(F.data == "admin:find")
async def find_start(
    callback: CallbackQuery, state: FSMContext, config: Settings
) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    await state.set_state(FindUser.waiting_id)
    await callback.message.answer(
        "🔎 Отправьте ID пользователя, например <code>VSP-UTKLB7</code>."
    )
    await callback.answer()


@router.message(FindUser.waiting_id)
async def find_input(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        return
    public_id = _normalize(message.text or "")
    text = await _card(db, public_id, tz)
    await state.clear()
    if text is None:
        await message.answer(
            "Пользователь с таким ID не найден.", reply_markup=inline.admin_panel_menu()
        )
        return
    await message.answer(text, reply_markup=inline.admin_user_menu(public_id))


@router.callback_query(F.data == "admin:grant_start")
async def grant_start(
    callback: CallbackQuery, state: FSMContext, config: Settings
) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    await state.set_state(GrantUser.waiting_id)
    await callback.message.answer(
        "➕ Отправьте ID пользователя, которому продлить подписку."
    )
    await callback.answer()


@router.message(GrantUser.waiting_id)
async def grant_input_id(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Settings,
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        return
    public_id = _normalize(message.text or "")
    if await db.user_by_public_id(public_id) is None:
        await message.answer(
            "Пользователь с таким ID не найден. Попробуйте ещё раз через админку."
        )
        await state.clear()
        return
    await state.update_data(public_id=public_id)
    await state.set_state(GrantUser.waiting_days)
    await message.answer(
        f"На сколько дней продлить <code>{public_id}</code>? Отправьте число, например 30."
    )


@router.message(GrantUser.waiting_days)
async def grant_input_days(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        return
    raw = (message.text or "").strip().lstrip("+")
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_GRANT_DAYS:
        await message.answer(f"Нужно число от 1 до {MAX_GRANT_DAYS}. Попробуйте ещё раз.")
        return
    days = int(raw)
    data = await state.get_data()
    public_id = data.get("public_id")
    await state.clear()
    row = await db.user_by_public_id(public_id) if public_id else None
    if row is None:
        await message.answer(
            "Пользователь не найден.", reply_markup=inline.admin_panel_menu()
        )
        return
    expires_at = await db.extend_subscription(int(row["user_id"]), days)
    await message.answer(
        fmt.admin_grant_text(public_id, days, expires_at, tz),
        reply_markup=inline.admin_panel_menu(),
    )


@router.callback_query(F.data.startswith("admin:add:"))
async def add_days(
    callback: CallbackQuery,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    try:
        _, _, public_id, days_raw = callback.data.split(":")
        days = int(days_raw)
    except ValueError:
        await callback.answer("Некорректное действие", show_alert=True)
        return
    row = await db.user_by_public_id(public_id)
    if row is None:
        await callback.answer("Пользователь не найден", show_alert=True)
        return
    expires_at = await db.extend_subscription(int(row["user_id"]), days)
    text = await _card(db, public_id, tz) or ""
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    try:
        await callback.message.edit_text(
            text,
            reply_markup=inline.admin_user_menu(public_id),
        )
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            await callback.message.answer(
                text, reply_markup=inline.admin_user_menu(public_id)
            )
    await callback.answer(f"Продлено на {days} дн. До {until}")


@router.message(Command("users"))
async def cmd_users(message: Message, db: Database, config: Settings) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        await _deny(message)
        return
    await message.answer(
        await _panel_text(db), reply_markup=inline.admin_panel_menu()
    )


@router.message(Command("user"))
async def cmd_user(
    message: Message,
    command: CommandObject,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        await _deny(message)
        return
    public_id = _normalize(command.args or "")
    if not public_id:
        await message.answer("Использование: <code>/user VSP-XXXXXX</code>")
        return
    text = await _card(db, public_id, tz)
    if text is None:
        await message.answer("Пользователь с таким ID не найден.")
        return
    await message.answer(text, reply_markup=inline.admin_user_menu(public_id))


@router.message(Command("grant"))
async def cmd_grant(
    message: Message,
    command: CommandObject,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        await _deny(message)
        return
    parts = (command.args or "").split()
    if len(parts) != 2 or not parts[1].lstrip("+").isdigit():
        await message.answer(
            "Использование: <code>/grant VSP-XXXXXX 30</code> — ID и число дней."
        )
        return
    public_id, days_raw = _normalize(parts[0]), int(parts[1].lstrip("+"))
    if not 1 <= days_raw <= MAX_GRANT_DAYS:
        await message.answer(f"Число дней должно быть от 1 до {MAX_GRANT_DAYS}.")
        return
    row = await db.user_by_public_id(public_id)
    if row is None:
        await message.answer("Пользователь с таким ID не найден.")
        return
    expires_at = await db.extend_subscription(int(row["user_id"]), days_raw)
    await message.answer(fmt.admin_grant_text(public_id, days_raw, expires_at, tz))


async def _deny(message: Message) -> None:
    await message.answer(
        "Команда доступна только администратору бота. "
        "Поддержка может проверить подписку по вашему ID из команды /id."
    )


class PromoCreate(StatesGroup):
    waiting_days = State()
    waiting_uses = State()


PROMO_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _new_promo_code() -> str:
    block = "".join(secrets.choice(PROMO_ALPHABET) for _ in range(8))
    return f"VSP-{block[:4]}-{block[4:]}"


async def _promo_screen(db: Database, tz: tzinfo) -> tuple[str, object]:
    promos = await db.list_promos(active_only=True)
    return fmt.promo_list_text(promos, tz), inline.promo_list_menu(promos)


@router.callback_query(F.data == "admin:promos")
async def promo_list(callback: CallbackQuery, db: Database, config: Settings, tz: tzinfo) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    text, markup = await _promo_screen(db, tz)
    await callback.message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
    await callback.answer()


@router.callback_query(F.data == "admin:promo_new")
async def promo_new(callback: CallbackQuery, state: FSMContext, config: Settings) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    await state.set_state(PromoCreate.waiting_days)
    await callback.message.edit_text(
        "🎟 <b>Новый промокод</b>\n\n"
        f"Сколько дней подписки он даёт? Введите число от 1 до {MAX_GRANT_DAYS}.",
    )
    await callback.answer()


@router.message(PromoCreate.waiting_days)
async def promo_days(message: Message, state: FSMContext, config: Settings) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        return
    raw = (message.text or "").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_GRANT_DAYS:
        await message.answer(f"Введите число дней от 1 до {MAX_GRANT_DAYS}.")
        return
    await state.update_data(days=int(raw))
    await state.set_state(PromoCreate.waiting_uses)
    await message.answer("Сколько раз код можно активировать? Введите число, например 1.")


@router.message(PromoCreate.waiting_uses)
async def promo_uses(
    message: Message, state: FSMContext, db: Database, config: Settings, tz: tzinfo
) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None, config):
        return
    raw = (message.text or "").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= 10000:
        await message.answer("Введите число активаций от 1 до 10000.")
        return
    data = await state.get_data()
    days = int(data.get("days", 0))
    await state.clear()
    if not days:
        await message.answer("Не удалось сохранить дни. Начните заново: /admin → Промокоды.")
        return
    code = _new_promo_code()
    await db.create_promo(
        code, days, int(raw), message.from_user.id if message.from_user else None
    )
    await message.answer(fmt.promo_created_text(code, days, int(raw)))
    text, markup = await _promo_screen(db, tz)
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("admin:promo_off:"))
async def promo_off(callback: CallbackQuery, db: Database, config: Settings, tz: tzinfo) -> None:
    if not _is_admin(callback.from_user.id, config):
        await callback.answer("Раздел только для администратора", show_alert=True)
        return
    code = callback.data.split(":", 2)[2]
    stopped = await db.disable_promo(code)
    text, markup = await _promo_screen(db, tz)
    await callback.message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
    await callback.answer("Промокод отключён" if stopped else "Уже отключён")

