"""Пересинхронизировать состояние подключений с Telegram.

Использование на сервере:
    cd /opt/vantaspy && sudo -u vantaspy .venv/bin/python deploy/sync_connections.py [ID ...]

Без аргументов скрипт обновляет все подключения, уже записанные в базу.
С аргументами дополнительно пробует указанные ID (например, известные из старой базы).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from config import get_settings
from database.db import Database


async def main() -> None:
    settings = get_settings()
    db = Database(settings.db_path)
    await db.connect()
    bot = Bot(token=settings.bot_token)
    try:
        ids = await db.all_connection_ids()
        for cid in sys.argv[1:]:
            if cid not in ids:
                ids.append(cid)
        if not ids:
            print("В базе нет подключений. Включите бота в «Автоматизации чатов» и повторите.")
            return
        for cid in ids:
            try:
                conn = await bot.get_business_connection(cid)
            except TelegramAPIError as exc:
                print(f"{cid}: недоступно ({exc.__class__.__name__}) — подключение устарело")
                continue
            await db.touch_user(conn.user.id, conn.user.username, conn.user.full_name)
            await db.set_connection(conn.id, conn.user.id, conn.is_enabled)
            print(f"{cid}: сохранено, enabled={conn.is_enabled}, пользователь {conn.user.id}")
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
