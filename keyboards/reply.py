from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

MAIN_MENU_BUTTON = "🏠 Главное меню"


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=MAIN_MENU_BUTTON)]],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Меню всегда под рукой",
    )
