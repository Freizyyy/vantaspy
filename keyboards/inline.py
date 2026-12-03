from __future__ import annotations

from typing import Any, Mapping

from aiogram.types import CopyTextButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def _toggle(label: str, enabled: bool) -> str:
    return f"{label} — {'✅' if enabled else '🚫'}"


def main_menu(connected: bool, is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="🔗 Подключение" if connected else "🔌 Подключить бота",
        callback_data="menu:connect",
    )
    builder.button(text="⚙️ Настройки", callback_data="menu:settings")
    builder.button(text="📊 Статистика", callback_data="menu:stats")
    builder.button(text="💎 Подписка", callback_data="menu:subscription")
    builder.button(text="🎁 Пригласить друга", callback_data="menu:invite")
    builder.button(text="🛡️ FAQ и безопасность", callback_data="menu:faq")
    if is_admin:
        builder.button(text="🛠 Админка", callback_data="menu:admin")
        builder.adjust(1, 2, 2, 1, 1)
    else:
        builder.adjust(1, 2, 2, 1)
    return builder.as_markup()


def admin_panel_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔎 Найти по ID", callback_data="admin:find")
    builder.button(text="➕ Продлить по ID", callback_data="admin:grant_start")
    builder.button(text="🔄 Обновить", callback_data="admin:refresh")
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1, 1, 1, 1)
    return builder.as_markup()


def admin_user_menu(public_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="➕ 7 дней", callback_data=f"admin:add:{public_id}:7"
    )
    builder.button(
        text="➕ 30 дней", callback_data=f"admin:add:{public_id}:30"
    )
    builder.button(text="« Админка", callback_data="admin:refresh")
    builder.adjust(2, 1)
    return builder.as_markup()


def subscription_menu(
    active: bool,
    price_stars: int,
    subscription_days: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="⭐ Продлить подписку" if active else "💳 Оплатить подписку",
        callback_data="sub:choose",
    )
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1)
    return builder.as_markup()


def payment_methods_menu(
    price_stars: int,
    card_prices: list[tuple[str, str]] | None = None,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=f"⭐ Telegram Stars — {price_stars} звёзд",
        callback_data="sub:pay",
    )
    for code, label in card_prices or []:
        builder.button(
            text=f"💳 Картой или СБП — {label}",
            callback_data=f"sub:card:{code}",
        )
    builder.button(text="« Назад", callback_data="menu:subscription")
    builder.adjust(1)
    return builder.as_markup()


def card_payment_menu(link: str, order_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💳 Перейти к оплате", url=link)
    builder.button(text="✅ Я оплатил", callback_data=f"sub:check:{order_id}")
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1)
    return builder.as_markup()


def invite_menu(link: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="📋 Скопировать ссылку",
        copy_text=CopyTextButton(text=link),
    )
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1)
    return builder.as_markup()


def reminder_menu(price_stars: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=f"⭐ Продлить — {price_stars} звёзд", callback_data="sub:pay")
    builder.button(text="💎 Подробнее", callback_data="menu:subscription")
    builder.adjust(1)
    return builder.as_markup()


def connect_menu(username: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=f"📋 Скопировать @{username}",
        copy_text=CopyTextButton(text=f"@{username}"),
    )
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1)
    return builder.as_markup()


def settings_menu(settings: Mapping[str, Any]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=_toggle("🗑 Удаления", settings["notify_deleted"]),
        callback_data="settings:toggle:notify_deleted",
    )
    builder.button(
        text=_toggle("✏️ Правки", settings["notify_edited"]),
        callback_data="settings:toggle:notify_edited",
    )
    builder.button(
        text=_toggle("👤 Мои сообщения", settings["log_own"]),
        callback_data="settings:toggle:log_own",
    )
    builder.button(text="🧹 Очистить историю", callback_data="settings:clear")
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1, 1, 1, 1, 1)
    return builder.as_markup()


def clear_confirm_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Да, удалить всё", callback_data="settings:clear:confirm")
    builder.button(text="« Отмена", callback_data="menu:settings")
    builder.adjust(1)
    return builder.as_markup()


def faq_menu(support_username: str = "") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if support_username:
        builder.button(text="💬 Поддержка", url=f"https://t.me/{support_username}")
    builder.button(text="« В меню", callback_data="menu:main")
    builder.adjust(1)
    return builder.as_markup()


def back_menu(callback_data: str = "menu:main") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="« Назад", callback_data=callback_data)
    return builder.as_markup()
