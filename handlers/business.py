from __future__ import annotations

import asyncio
import logging
from datetime import tzinfo
from io import BytesIO

from aiogram import Bot, Router
from aiogram.enums import ContentType
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiogram.types import (
    BufferedInputFile,
    BusinessConnection,
    BusinessMessagesDeleted,
    Message,
)

from config import Settings
from database.db import Database
from keyboards import inline, reply
from utils import formatting as fmt
from utils.referral import award_referral
from utils.media_store import MediaStore

logger = logging.getLogger(__name__)

router = Router(name="business")

MEDIA_SENDERS = {
    "photo": "send_photo",
    "video": "send_video",
    "animation": "send_animation",
    "document": "send_document",
    "audio": "send_audio",
}


def _chat_title(message: Message) -> str:
    chat = message.chat
    if chat.title:
        return chat.title
    name = " ".join(part for part in (chat.first_name, chat.last_name) if part)
    if name:
        return name
    if chat.username:
        return f"@{chat.username}"
    return str(chat.id)


def _sender(message: Message) -> tuple[int, str, str | None]:
    user = message.from_user
    if user is None:
        return message.chat.id, _chat_title(message), message.chat.username
    return user.id, user.full_name, user.username


def _content(message: Message) -> tuple[str, str | None, str | None]:
    content_type = message.content_type
    if isinstance(content_type, ContentType):
        content_type = content_type.value
    content_type = str(content_type)
    text = message.text or message.caption
    file_id: str | None = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.video:
        file_id = message.video.file_id
    elif message.voice:
        file_id = message.voice.file_id
    elif message.video_note:
        file_id = message.video_note.file_id
    elif message.sticker:
        file_id = message.sticker.file_id
    elif message.document:
        file_id = message.document.file_id
    elif message.animation:
        file_id = message.animation.file_id
    elif message.audio:
        file_id = message.audio.file_id
    return content_type, text, file_id


def _media_size(message: Message) -> int | None:
    for part in (message.video, message.document, message.audio, message.animation, message.voice):
        if part is not None:
            return getattr(part, "file_size", None)
    if message.photo:
        return message.photo[-1].file_size
    if message.video_note:
        return message.video_note.file_size
    if message.sticker:
        return message.sticker.file_size
    return None


async def _store_media(
    message: Message, bot: Bot, media: MediaStore, file_id: str | None
) -> str | None:
    """Скачивает вложение сразу, чтобы оно не пропало вместе с сообщением."""
    if not file_id:
        return None
    size = _media_size(message)
    if not media.allows(size):
        return None
    try:
        buffer = BytesIO()
        await bot.download(file_id, destination=buffer)
        return media.save(buffer.getvalue())
    except TelegramAPIError:
        logger.warning("Не удалось скачать вложение %s", message.content_type)
        return None
    except Exception:
        logger.warning("Ошибка сохранения вложения", exc_info=True)
        return None


async def _notify(bot: Bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id, text, reply_markup=reply.main_menu())
    except TelegramForbiddenError:
        logger.info("Пользователь %s заблокировал бота", chat_id)
    except TelegramAPIError:
        logger.warning("Не удалось отправить уведомление %s", chat_id, exc_info=True)


def _fname(row: dict) -> str:
    return f"vantaspy-{row['message_id']}.{fmt.MEDIA_EXT.get(row['content_type'], 'bin')}"


def _payload(row: dict, media: MediaStore | None) -> str | BufferedInputFile:
    data = media.load(row.get("media_file")) if media else None
    if data:
        return BufferedInputFile(data, filename=_fname(row))
    return row["file_id"]


async def _send_media(
    bot: Bot,
    chat_id: int,
    row: dict,
    caption: str,
    tz: tzinfo,
    media: MediaStore | None = None,
) -> None:
    content_type = row["content_type"]
    file = _payload(row, media)
    method_name = MEDIA_SENDERS.get(content_type)
    try:
        if method_name:
            method = getattr(bot, method_name)
            await method(chat_id, file, caption=caption)
        elif content_type == "voice":
            await bot.send_voice(chat_id, file)
            await bot.send_message(chat_id, caption)
        elif content_type == "video_note":
            await bot.send_video_note(chat_id, file)
            await bot.send_message(chat_id, caption)
        elif content_type == "sticker":
            await bot.send_sticker(chat_id, file)
            await bot.send_message(chat_id, caption)
        else:
            await bot.send_message(chat_id, fmt.deleted_card(row, tz))

    except TelegramAPIError:
        logger.warning(
            "Не удалось переотправить вложение (%s) пользователю %s",
            content_type,
            chat_id,
            exc_info=True,
        )
        await _notify(bot, chat_id, fmt.deleted_card(row, tz))


@router.business_connection()
async def on_business_connection(
    event: BusinessConnection,
    bot: Bot,
    db: Database,
    config: Settings,
    tz: tzinfo,
) -> None:
    owner = event.user
    await db.touch_user(owner.id, owner.username, owner.full_name)
    previous = await db.get_connection(event.id)
    was_enabled = bool(previous and previous["is_enabled"])
    await db.set_connection(event.id, owner.id, event.is_enabled)
    logger.info(
        "Подключение %s: enabled=%s, пользователь %s", event.id, event.is_enabled, owner.id
    )
    if event.is_enabled == was_enabled:
        return
    if event.is_enabled:
        me = await bot.me()
        text = fmt.connection_enabled_text(me.full_name or f"@{me.username}")
    else:
        text = fmt.connection_disabled_text()
    try:
        await bot.send_message(
            event.user_chat_id,
            text,
            reply_markup=inline.main_menu(event.is_enabled),
        )
    except TelegramAPIError:
        logger.warning(
            "Не удалось сообщить о подключении пользователю %s", owner.id, exc_info=True
        )
    else:
        if event.is_enabled:
            await award_referral(bot, db, config, tz, owner.id)


KEEP_ALWAYS = {"/keep", "/save", "/сохр"}
KEEP_FALLBACK_COUNT = 10


def _keep_commands(settings_row) -> tuple[str, ...]:
    custom = (settings_row["save_command"] or "keep").strip().lstrip("/").lower()
    return tuple(KEEP_ALWAYS) + (f"/{custom}",)


def _is_keep_command(message: Message, commands: tuple[str, ...]) -> bool:
    parts = (message.text or "").split()
    if not parts:
        return False
    first = parts[0].lower().split("@", 1)[0]
    return first in commands


async def _keep_command(
    message: Message, bot: Bot, db: Database, tz: tzinfo, media: MediaStore,
    commands: tuple[str, ...],
) -> None:
    connection_id = message.business_connection_id
    if not connection_id:
        return
    connection = await db.get_connection(connection_id)
    if connection is None or not connection["is_enabled"]:
        return
    owner_id = int(connection["user_id"])
    sender_id, _, _ = _sender(message)
    if sender_id != owner_id:
        return
    if not await db.has_active_subscription(owner_id):
        return
    if not _is_keep_command(message, commands):
        return

    if message.reply_to_message:
        target = message.reply_to_message
        content_type, text, file_id = _content(target)
        sender_id, sender_name, sender_username = _sender(target)
        media_file = await _store_media(target, bot, media, file_id)
        await db.save_message(
            connection_id=connection_id,
            chat_id=target.chat.id,
            chat_title=_chat_title(target),
            message_id=target.message_id,
            sender_id=sender_id,
            sender_name=sender_name,
            sender_username=sender_username,
            text=text,
            content_type=content_type,
            file_id=file_id,
            timestamp=int(target.date.timestamp()),
            media_file=media_file,
        )
        await db.mark_saved(connection_id, target.chat.id, target.message_id)
        row = await db.get_message(connection_id, target.chat.id, target.message_id)
        if row is not None:
            caption = fmt.saved_card(row, tz)
            if row["file_id"] and row["content_type"] in fmt.MEDIA_TYPES:
                await _send_media(bot, owner_id, row, caption, tz, media)
            else:
                await _notify(bot, owner_id, caption)
    else:
        rows = await db.get_messages(
            connection_id, message.chat.id, list(range(message.message_id - KEEP_FALLBACK_COUNT, message.message_id))
        )
        if rows:
            await _notify(bot, owner_id, fmt.saved_batch_card(rows, tz))
        else:
            await _notify(bot, owner_id, f"Нечего сохранять: ответьте командой {commands[-1]} на нужное сообщение.")

    try:
        await bot.delete_business_messages(
            business_connection_id=connection_id, message_ids=[message.message_id]
        )
    except TelegramAPIError:
        logger.info("Не удалось удалить команду из чата %s", message.chat.id)


@router.business_message()
async def on_business_message(
    message: Message, bot: Bot, db: Database, tz: tzinfo, media: MediaStore
) -> None:
    connection_id = message.business_connection_id
    if not connection_id:
        return
    connection = await db.get_connection(connection_id)
    if connection is None or not connection["is_enabled"]:
        return
    settings_row = await db.get_settings(int(connection["user_id"]))
    commands = _keep_commands(settings_row)
    if _is_keep_command(message, commands):
        await _keep_command(message, bot, db, tz, media, commands)
        return
    if not await db.has_active_subscription(int(connection["user_id"])):
        return
    content_type, text, file_id = _content(message)
    sender_id, sender_name, sender_username = _sender(message)
    media_file = await _store_media(message, bot, media, file_id)
    await db.save_message(
        connection_id=connection_id,
        chat_id=message.chat.id,
        chat_title=_chat_title(message),
        message_id=message.message_id,
        sender_id=sender_id,
        sender_name=sender_name,
        sender_username=sender_username,
        text=text,
        content_type=content_type,
        file_id=file_id,
        timestamp=int(message.date.timestamp()),
        media_file=media_file,
    )


@router.edited_business_message()
async def on_edited_business_message(
    message: Message, bot: Bot, db: Database, tz: tzinfo
) -> None:
    connection_id = message.business_connection_id
    if not connection_id:
        return
    connection = await db.get_connection(connection_id)
    if connection is None or not connection["is_enabled"]:
        return
    owner_id = int(connection["user_id"])
    if not await db.has_active_subscription(owner_id):
        return
    previous = await db.get_message(connection_id, message.chat.id, message.message_id)
    content_type, new_text, file_id = _content(message)
    edited_at = message.edit_date or int(message.date.timestamp())
    await db.update_message(
        connection_id,
        message.chat.id,
        message.message_id,
        text=new_text,
        content_type=content_type,
        file_id=file_id,
        edited_at=edited_at,
    )
    if previous is None:
        return
    await db.increment_stat(owner_id, "edits_caught")

    settings = await db.get_settings(owner_id)
    sender_id, sender_name, sender_username = _sender(message)
    if not settings["notify_edited"]:
        return
    if not settings["log_own"] and sender_id == owner_id:
        return

    row = {
        "chat_title": previous["chat_title"],
        "sender_id": previous["sender_id"],
        "sender_name": previous["sender_name"],
        "sender_username": previous["sender_username"],
        "timestamp": previous["timestamp"],
        "content_type": content_type,
        "text": new_text,
    }
    await _notify(
        bot,
        owner_id,
        fmt.edit_card(row, previous["text"], new_text, tz),
    )


@router.deleted_business_messages()
async def on_deleted_business_messages(
    event: BusinessMessagesDeleted, bot: Bot, db: Database, tz: tzinfo, media: MediaStore
) -> None:
    connection = await db.get_connection(event.business_connection_id)
    if connection is None or not connection["is_enabled"]:
        return
    owner_id = int(connection["user_id"])
    if not await db.has_active_subscription(owner_id):
        return
    settings = await db.get_settings(owner_id)
    if not settings["notify_deleted"]:
        return

    rows = [
        dict(row)
        for row in await db.get_messages(
            event.business_connection_id, event.chat.id, event.message_ids
        )
    ]
    if not settings["log_own"]:
        rows = [row for row in rows if row["sender_id"] != owner_id]
    if not rows:
        return

    await db.increment_stat(owner_id, "deletions_caught", len(rows))

    media_rows = [
        row
        for row in rows
        if row["file_id"] and row["content_type"] in fmt.MEDIA_TYPES
    ]
    media_ids = {row["id"] for row in media_rows}
    text_rows = [row for row in rows if row["id"] not in media_ids]

    if len(rows) == 1 and media_rows:
        await _send_media(
            bot,
            owner_id,
            media_rows[0],
            fmt.deleted_media_caption(media_rows[0], tz),
            tz,
            media,
        )
        return

    if len(text_rows) == 1:
        await _notify(bot, owner_id, fmt.deleted_card(text_rows[0], tz))
    elif text_rows:
        await _notify(bot, owner_id, fmt.deleted_batch_card(text_rows, tz))

    for row in media_rows:
        await _send_media(
            bot,
            owner_id,
            row,
            fmt.deleted_media_caption(row, tz),
            tz,
            media,
        )
        await asyncio.sleep(0.3)
