from __future__ import annotations

from pathlib import Path

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardMarkup

CONNECT_PHOTO = Path(__file__).resolve().parent.parent / "assets" / "connect-guide.jpg"
SETTINGS_PHOTO = Path(__file__).resolve().parent.parent / "assets" / "settings-guide.jpg"
STATS_PHOTO = Path(__file__).resolve().parent.parent / "assets" / "stats-guide.jpg"
FAQ_PHOTO = Path(__file__).resolve().parent.parent / "assets" / "faq-guide.jpg"


async def render(
    callback: CallbackQuery,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    message = callback.message
    if message is None:
        await callback.answer()
        return
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            if message.photo or message.caption is not None:
                try:
                    await message.delete()
                except TelegramAPIError:
                    pass
            await message.answer(text, reply_markup=markup)
    await callback.answer()


async def render_photo(
    callback: CallbackQuery,
    photo: Path,
    caption: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    message = callback.message
    if message is None:
        await callback.answer()
        return
    if message.photo:
        try:
            await message.edit_caption(caption=caption, reply_markup=markup)
            await callback.answer()
            return
        except TelegramBadRequest as error:
            if "message is not modified" in str(error).lower():
                await callback.answer()
                return
    await message.answer_photo(
        FSInputFile(photo), caption=caption, reply_markup=markup
    )
    try:
        await message.delete()
    except TelegramAPIError:
        pass
    await callback.answer()
