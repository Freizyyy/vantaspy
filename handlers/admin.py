from __future__ import annotations

from datetime import tzinfo

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from config import Settings
from database.db import Database
from utils import formatting as fmt

router = Router(name="admin")

MAX_GRANT_DAYS = 3650


def _is_admin(message: Message, config: Settings) -> bool:
    user = message.from_user
    return user is not None and user.id in config.admin_user_ids


async def _deny(message: Message) -> None:
    await message.answer(
        "Команда доступна только администратору бота. "
        "Поддержка может проверить подписку по вашему ID из команды /id."
    )


@router.message(Command("users"))
async def cmd_users(message: Message, db: Database, config: Settings) -> None:
    if not _is_admin(message, config):
        await _deny(message)
        return
    summary = await db.users_summary()
    await message.answer(fmt.admin_users_text(summary))


@router.message(Command("user"))
async def cmd_user(
    message: Message,
    command: CommandObject,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message, config):
        await _deny(message)
        return
    public_id = (command.args or "").strip().upper()
    if not public_id:
        await message.answer("Использование: <code>/user VSP-XXXXXX</code>")
        return
    row = await db.user_by_public_id(public_id)
    if row is None:
        await message.answer("Пользователь с таким ID не найден.")
        return
    user_id = int(row["user_id"])
    info = await db.subscription_info(user_id)
    connections = await db.active_connections(user_id)
    messages = await db.count_messages(user_id)
    await message.answer(
        fmt.admin_user_text(row, info, connections, messages, tz)
    )


@router.message(Command("grant"))
async def cmd_grant(
    message: Message,
    command: CommandObject,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    if not _is_admin(message, config):
        await _deny(message)
        return
    parts = (command.args or "").split()
    if len(parts) != 2 or not parts[1].lstrip("+").isdigit():
        await message.answer(
            "Использование: <code>/grant VSP-XXXXXX 30</code> — ID и число дней."
        )
        return
    public_id, days_raw = parts[0].upper(), int(parts[1].lstrip("+"))
    if not 1 <= days_raw <= MAX_GRANT_DAYS:
        await message.answer(f"Число дней должно быть от 1 до {MAX_GRANT_DAYS}.")
        return
    row = await db.user_by_public_id(public_id)
    if row is None:
        await message.answer("Пользователь с таким ID не найден.")
        return
    expires_at = await db.extend_subscription(int(row["user_id"]), days_raw)
    await message.answer(fmt.admin_grant_text(public_id, days_raw, expires_at, tz))
