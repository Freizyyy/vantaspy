from __future__ import annotations

import html
from datetime import datetime, tzinfo
from typing import Any, Mapping, Sequence

MEDIA_LABELS = {
    "photo": "🖼 Фото",
    "video": "🎬 Видео",
    "voice": "🎤 Голосовое",
    "video_note": "⭕️ Видеосообщение",
    "sticker": "🎨 Стикер",
    "document": "📎 Документ",
    "animation": "🎞 GIF",
    "audio": "🎧 Аудио",
    "location": "📍 Геопозиция",
    "contact": "👤 Контакт",
    "poll": "📊 Опрос",
}

MEDIA_TYPES = frozenset(MEDIA_LABELS)
MEDIA_EXT = {
    "photo": "jpg",
    "video": "mp4",
    "voice": "ogg",
    "video_note": "mp4",
    "sticker": "webp",
    "document": "bin",
    "animation": "mp4",
    "audio": "mp3",
}
CAPTION_TYPES = frozenset({"photo", "video", "document", "audio", "animation"})

CARD_LIMIT = 3800
CAPTION_LIMIT = 900
ITEM_LIMIT = 160


def esc(value: Any) -> str:
    return html.escape(str(value), quote=False)


def clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def human(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def fmt_dt(timestamp: int, tz: tzinfo) -> str:
    return datetime.fromtimestamp(timestamp, tz).strftime("%d.%m.%Y · %H:%M")


def fmt_range(first: int, last: int, tz: tzinfo) -> str:
    start = datetime.fromtimestamp(first, tz)
    end = datetime.fromtimestamp(last, tz)
    if start.date() == end.date():
        if start == end:
            return start.strftime("%d.%m.%Y · %H:%M")
        return f"{start.strftime('%d.%m.%Y')} · {start.strftime('%H:%M')}–{end.strftime('%H:%M')}"
    return f"{start.strftime('%d.%m.%Y')} – {end.strftime('%d.%m.%Y')}"


def user_link(user_id: int, name: str) -> str:
    label = esc(name or "Пользователь")
    if user_id > 0:
        return f'<a href="tg://user?id={user_id}">{label}</a>'
    return label


def media_label(content_type: str) -> str:
    return MEDIA_LABELS.get(content_type, "📎 Вложение")


def preview(row: Mapping[str, Any], limit: int = ITEM_LIMIT) -> str:
    text = (row.get("text") or "").strip()
    label = media_label(row.get("content_type") or "text")
    if row.get("content_type", "text") == "text":
        return esc(clip(text, limit)) or "<i>текст недоступен</i>"
    if text:
        return f"{label}\n{esc(clip(text, limit))}"
    return label


def _sender(row: Mapping[str, Any]) -> str:
    line = user_link(int(row.get("sender_id") or 0), row.get("sender_name") or "")
    username = row.get("sender_username")
    if username:
        line += f" <code>@{esc(username)}</code>"
    return line


def _meta(row: Mapping[str, Any], tz: tzinfo, when: str | None = None) -> str:
    chat = esc(row.get("chat_title") or "Личный чат")
    stamp = when or fmt_dt(int(row["timestamp"]), tz)
    return f"👤 {_sender(row)}  ·  💬 {chat}  ·  🕒 {stamp}"


def menu_text(
    bot_name: str,
    connected: bool,
    stats: Mapping[str, int],
    subscription: str,
) -> str:
    if connected:
        status = "🟢 <b>Мониторинг включён</b>\n<i>Бот сохраняет сообщения из выбранных чатов.</i>"
    else:
        status = "🔴 <b>Бот не подключён</b>\n<i>Подключите его, чтобы начать отслеживание.</i>"

    return (
        f"<b>{esc(bot_name)}</b>\n"
        f"<i>незаметный страж ваших переписок</i>\n"
        f"\n"
        f"{status}\n"
        f"\n"
        f"<blockquote>🗑 Удалено <b>{human(stats.get('deleted', 0))}</b>\n"
        f"✏️ Изменено <b>{human(stats.get('edited', 0))}</b></blockquote>\n"
        f"\n"
        f"{subscription}"
    )


def subscription_line(info: Mapping[str, Any]) -> str:
    if not info.get("active"):
        return "💎 <b>Подписка не активна</b> — откройте раздел «Подписка»."
    days = int(info.get("days_left", 0))
    plan = info.get("plan")
    if plan == "trial":
        return f"🎁 <b>Пробный период</b> · осталось {days} дн."
    if plan == "promo":
        return f"🎁 <b>Бесплатный месяц</b> · осталось {days} дн."
    return f"💎 <b>Подписка</b> · осталось {days} дн."


def connect_text(username: str, connected: bool) -> str:
    if connected:
        intro = (
            "🔗 <b>Бот подключён</b>\n"
            "\n"
            "<i>Пригодится, если вы сменили чаты или подключаете бота заново.</i>"
        )
    else:
        intro = (
            "🔌 <b>Как подключить бота</b>\n"
            "\n"
            "<i>Доступ к личным перепискам Telegram даёт только с вашего согласия — "
            "через «Автоматизацию чатов». Пароль и код входа не нужны.</i>"
        )
    return (
        f"{intro}\n"
        f"\n"
        f"1️⃣ Откройте <b>Мой профиль → Изменить</b>\n"
        f"2️⃣ Перейдите в раздел <b>Автоматизация чатов</b>\n"
        f"3️⃣ Введите <code>@{esc(username)}</code> и выберите бота\n"
        f"4️⃣ Укажите, за какими переписками следить, и нажмите <b>Сохранить</b>\n"
        f"\n"
        f"<b>Нужен ли Telegram Premium?</b>\n"
        f"Нет, «Автоматизация чатов» доступна на всех аккаунтах бесплатно.\n"
        f"\n"
        f"<blockquote>✅ Бот напишет сюда сразу после подключения.\n"
        f"💡 Чтобы добавить или убрать конкретный чат, вернитесь в это же меню Telegram.\n"
        f"Бот должен быть запущен — иначе Telegram не покажет его в списке.</blockquote>"
    )


def settings_text(settings: Mapping[str, Any]) -> str:
    def state(value: Any) -> str:
        return "✅ включено" if value else "🚫 выключено"

    return (
        "⚙️ <b>Настройки</b>\n"
        "\n"
        "<i>Меняются сразу, перезапуск не нужен.</i>\n"
        "\n"
        f"🗑 Удаления — <b>{state(settings['notify_deleted'])}</b>\n"
        f"✏️ Правки — <b>{state(settings['notify_edited'])}</b>\n"
        f"👤 Мои сообщения — <b>{state(settings['log_own'])}</b>\n"
        f"🔖 Команда сохранения — <b>/{esc(settings.get('save_command') or 'keep')}</b>\n"
        "\n"
        "<blockquote>«Мои сообщения» — уведомления о том, что вы сами удалили "
        "или изменили. Обычно это лишнее, поэтому по умолчанию выключено.</blockquote>"
    )


def save_command_text(current: str) -> str:
    return (
        "🔖 <b>Команда сохранения</b>\n"
        "\n"
        f"Сейчас: <code>/{esc(current or 'keep')}</code>\n"
        "\n"
        "Ответьте этой командой на сообщение в подключённом чате, чтобы бот "
        "прислал его копию сюда, включая фото и видео.\n"
        "\n"
        "Пришлите новое имя команды без слэша: 2–20 символов, латиница, цифры "
        "и подчёркивание. Например: <code>save</code> или <code>keep_photo</code>."
    )


def save_command_saved_text(command: str) -> str:
    return (
        "✅ <b>Готово</b>\n"
        "\n"
        f"Теперь сохраняю по <code>/{esc(command)}</code> в подключённых чатах. "
        "Команда /keep тоже продолжает работать."
    )


def history_cleared_text(removed: int) -> str:
    return (
        "🧹 <b>История очищена</b>\n"
        "\n"
        f"Удалено записей: <b>{human(removed)}</b>\n"
        f"Счётчики сброшены.\n"
        "\n"
        "<i>Бот продолжает сохранять новые сообщения.</i>"
    )


def stats_text(stats: Mapping[str, int]) -> str:
    return (
        "📊 <b>Статистика</b>\n"
        "\n"
        f"📥 Сохранено сообщений — <b>{human(stats.get('saved', 0))}</b>\n"
        f"🗑 Спасено удалённых — <b>{human(stats.get('deleted', 0))}</b>\n"
        f"✏️ Отслежено правок — <b>{human(stats.get('edited', 0))}</b>\n"
        f"🔗 Активных подключений — <b>{human(stats.get('connections', 0))}</b>\n"
        "\n"
        "<i>Считается с момента установки бота.</i>"
    )


def faq_text(
    support_username: str = "",
    price_stars: int = 100,
    subscription_days: int = 30,
    trial_days: int = 3,
) -> str:
    if support_username:
        support = (
            "Остались вопросы? Напишите в поддержку: "
            f"<a href=\"https://t.me/{esc(support_username)}\">@{esc(support_username)}</a>"
        )
    else:
        support = "Остались вопросы? Напишите в поддержку."
    return (
        "❓ <b>Частые вопросы и безопасность</b>\n"
        "\n"
        "<b>Это безопасно для аккаунта?</b>\n"
        "Да. Бот работает через официальную функцию Telegram «Автоматизация чатов» — "
        "без передачи паролей, кодов входа и сторонних клиентов.\n"
        "\n"
        "<b>Нужен ли Telegram Premium?</b>\n"
        "Нет, подключение доступно всем пользователям.\n"
        "\n"
        "<b>Где работает мониторинг?</b>\n"
        "Только в личных переписках. Группы, каналы и секретные чаты недоступны "
        "из-за ограничений Telegram.\n"
        "\n"
        "<b>Как сохранить сообщение?</b>\n"
        "В подключённом чате ответьте командой /keep на нужное сообщение — бот "
        "пришлёт копию в этот чат. Работает и для исчезающих сообщений, если "
        "Telegram успел их передать.\n"
        "\n"
        f"{support}"
    )


def subscription_text(
    info: Mapping[str, Any],
    tz: tzinfo,
    price_stars: int,
    subscription_days: int,
) -> str:
    if not info.get("active"):
        status = (
            "🔒 <b>Подписка не активна</b>\n"
            "<i>Оформите подписку, чтобы снова получать уведомления.</i>"
        )
    else:
        until = datetime.fromtimestamp(int(info["expires_at"]), tz).strftime("%d.%m.%Y")
        days = int(info.get("days_left", 0))
        if info.get("plan") == "trial":
            status = f"🎁 <b>Пробный период</b> · до {until} (осталось {days} дн.)"
        elif info.get("plan") == "promo":
            status = f"🎁 <b>Бесплатный месяц</b> · до {until} (осталось {days} дн.)"
        else:
            status = f"✅ <b>Подписка активна</b> · до {until} (осталось {days} дн.)"

    return (
        "💎 <b>Подписка</b>\n"
        "\n"
        f"{status}\n"
        "\n"
        "<b>Что входит</b>\n"
        "• уведомления об удалениях и правках\n"
        "• фото, видео, голосовые и стикеры\n"
        "• любое число личных чатов\n"
        "\n"
        f"<blockquote>⭐ <b>{price_stars} звёзд</b> — {subscription_days} дней</blockquote>"
    )


def promo_success_text(expires_at: int, tz: tzinfo) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    return (
        "🎉 <b>Промокод активирован</b>\n"
        "\n"
        f"Дни подписки добавлены. Подписка активна до <b>{until}</b>."
    )


def promo_used_text() -> str:
    return (
        "🚫 <b>Промокод уже использован</b>\n"
        "\n"
        "<i>Один промокод можно активировать только раз.</i>"
    )


def payment_success_text(expires_at: int, tz: tzinfo) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    return (
        "✅ <b>Оплата получена</b>\n"
        "\n"
        f"Подписка продлена до <b>{until}</b>.\n"
        "\n"
        "Спасибо, что пользуетесь VantaSpy!"
    )


def reminder_expiring_text(
    days_left: int, expires_at: int, tz: tzinfo, price_stars: int, subscription_days: int
) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    day_word = "день" if days_left == 1 else "дня" if days_left < 5 else "дней"
    return (
        "⏳ <b>Подписка заканчивается</b>\n"
        "\n"
        f"Осталось {days_left} {day_word} — до <b>{until}</b>.\n"
        "После этого уведомления об удалённых и изменённых сообщениях "
        "перестанут приходить.\n"
        "\n"
        f"<blockquote>⭐ Продлить: {price_stars} звёзд — {subscription_days} дней. "
        "Подключения и настройки сохранятся.</blockquote>"
    )


def reminder_expired_text(
    expires_at: int, tz: tzinfo, price_stars: int, subscription_days: int
) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    return (
        "🔒 <b>Подписка закончилась</b>\n"
        "\n"
        f"Уведомления приостановлены с {until}. Подключения и настройки сохранены — "
        "после оплаты слежка продолжится сразу.\n"
        "\n"
        f"<blockquote>⭐ Вернуть за {price_stars} звёзд — {subscription_days} дней.</blockquote>"
    )


def public_id_text(public_id: str) -> str:
    return (
        "🆔 <b>Ваш идентификатор</b>\n"
        "\n"
        f"<code>{esc(public_id)}</code>\n"
        "\n"
        "<i>Покажите его поддержке, если попросят — по нему проверят подписку "
        "и продлят её. Больше нигде в боте он не отображается.</i>"
    )


def admin_panel_text(summary: Mapping[str, int]) -> str:
    return (
        "🛠 <b>Админка</b>\n"
        "\n"
        f"Пользователей — <b>{human(summary.get('total', 0))}</b>\n"
        f"Активных подписок — <b>{human(summary.get('active', 0))}</b>\n"
        f"Истёкших подписок — <b>{human(summary.get('expired', 0))}</b>\n"
        f"Подключений — <b>{human(summary.get('connections', 0))}</b>\n"
        "\n"
        "<i>Найдите человека по ID или продлите подписку — ID присылает "
        "сам пользователь по команде /id.</i>"
    )


def admin_users_text(summary: Mapping[str, int]) -> str:
    return (
        "👥 <b>Пользователи</b>\n"
        "\n"
        f"Всего — <b>{human(summary.get('total', 0))}</b>\n"
        f"Активных подписок — <b>{human(summary.get('active', 0))}</b>\n"
        f"Истёкших подписок — <b>{human(summary.get('expired', 0))}</b>\n"
        f"Активных подключений — <b>{human(summary.get('connections', 0))}</b>"
    )


def promo_list_text(promos: list[Mapping[str, Any]], tz: tzinfo) -> str:
    if not promos:
        return (
            "🎟 <b>Активные промокоды</b>\n\n"
            "<i>Активных кодов нет. Создайте новый — он даст дни подписки.</i>"
        )
    lines = ["🎟 <b>Активные промокоды</b>", ""]
    for promo in promos:
        lines.append(
            f"<code>{esc(promo['code'])}</code> — {promo['days']} дн., "
            f"{promo['uses']}/{promo['max_uses']}"
        )
    lines += [
        "",
        "<i>Использованные и отключённые коды здесь не показываются.</i>",
        "<i>Код одноразовый для каждого человека: второй раз он не сработает.</i>",
    ]
    return "\n".join(lines)


def promo_created_text(code: str, days: int, max_uses: int) -> str:
    return (
        "🎟 <b>Промокод создан</b>\n"
        "\n"
        f"Код: <code>{esc(code)}</code>\n"
        f"Даёт — <b>{days}</b> дн. подписки\n"
        f"Активаций — <b>{max_uses}</b>\n"
        "\n"
        "<i>Отправьте код пользователю. Активируется сообщением в чат с ботом.</i>"
    )


def admin_user_text(
    row: Mapping[str, Any],
    info: Mapping[str, Any],
    connections: int,
    messages: int,
    tz: tzinfo,
) -> str:
    created = datetime.fromtimestamp(int(row["created_at"]), tz).strftime("%d.%m.%Y")
    expires = datetime.fromtimestamp(int(info["expires_at"]), tz).strftime("%d.%m.%Y")
    username = f"@{row['username']}" if row["username"] else "без username"
    if info.get("active"):
        status = f"активна, осталось {info['days_left']} дн. (до {expires})"
    elif int(info.get("expires_at") or 0) <= 0:
        status = "нет подписки"
    else:
        status = f"не активна (истекла {expires})"
    return (
        f"🆔 <b>{esc(row['public_id'])}</b>\n"
        f"{esc(row['full_name'] or 'без имени')} · {esc(username)}\n"
        "\n"
        f"Тариф — <b>{esc(info.get('plan', 'trial'))}</b>\n"
        f"Подписка — {esc(status)}\n"
        f"С нами с {created}\n"
        f"Подключений — <b>{connections}</b>\n"
        f"Сохранённых сообщений — <b>{human(messages)}</b>"
    )


def admin_grant_text(public_id: str, days: int, expires_at: int, tz: tzinfo) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    return (
        "✅ <b>Подписка продлена</b>\n"
        "\n"
        f"Пользователь {esc(public_id)} — +{days} дн., теперь до <b>{until}</b>."
    )


def invite_text(link: str, invited: int, days: int) -> str:
    return (
        "🎁 <b>Пригласите друга</b>\n"
        "\n"
        f"За каждого друга, который подключит бота и получит первое "
        f"уведомление, вы получите <b>{days} дня подписки</b>.\n"
        "\n"
        f"<code>{esc(link)}</code>\n"
        "\n"
        f"<blockquote>Уже приглашено: <b>{invited}</b></blockquote>"
    )


def referral_bonus_text(days: int, expires_at: int, tz: tzinfo) -> str:
    until = datetime.fromtimestamp(expires_at, tz).strftime("%d.%m.%Y")
    return (
        f"🎁 <b>+{days} дня подписки</b>\n"
        "\n"
        "Ваш друг подключил бота и получил первое уведомление — бонус начислен.\n"
        "\n"
        f"Подписка активна до <b>{until}</b>."
    )


def connection_enabled_text(bot_name: str) -> str:
    return (
        "✅ <b>Бот подключён</b>\n"
        f"\n"
        f"<b>{esc(bot_name)}</b> работает — выберите чаты в «Автоматизации чатов», "
        f"и он начнёт их сохранять.\n"
        f"\n"
        f"<blockquote>Удалённые и изменённые сообщения будут приходить сюда.</blockquote>"
    )


def connection_disabled_text() -> str:
    return (
        "⏸ <b>Мониторинг приостановлен</b>\n"
        "\n"
        "Автоматизация чатов для бота выключена.\n"
        "\n"
        "<blockquote>Включить: Настройки → Автоматизация чатов.</blockquote>"
    )


def deleted_card(row: Mapping[str, Any], tz: tzinfo) -> str:
    content = preview(row)
    return (
        f"🗑 <b>Сообщение удалено</b>\n"
        f"<i>{_meta(row, tz)}</i>\n"
        f"\n"
        f"<blockquote>{clip(content, 1200)}</blockquote>"
    )[:CARD_LIMIT]


def saved_card(row: Mapping[str, Any], tz: tzinfo) -> str:
    content = preview(row)
    return (
        f"🔖 <b>Сохранено</b>\n"
        f"<i>{_meta(row, tz)}</i>\n"
        f"\n"
        f"<blockquote>{clip(content, 1200)}</blockquote>"
    )[:CARD_LIMIT]


def saved_batch_card(rows: Sequence[Mapping[str, Any]], tz: tzinfo) -> str:
    chat = esc(rows[0].get("chat_title") or "Личный чат")
    items = []
    for row in rows[-10:]:
        when = fmt_dt(int(row["timestamp"]), tz)
        items.append(f"• <i>{when}</i> — {clip(preview(row), ITEM_LIMIT)}")
    return (
        f"🔖 <b>Сохранены последние сообщения</b>\n"
        f"<i>{chat}</i>\n"
        f"\n"
        + "\n".join(items)
    )[:CARD_LIMIT]


def deleted_media_caption(row: Mapping[str, Any], tz: tzinfo) -> str:
    label = media_label(row.get("content_type") or "")
    caption = (row.get("text") or "").strip()
    lines = [f"🗑 <b>Удалено · {label}</b>", f"<i>{_meta(row, tz)}</i>"]
    if caption:
        lines += ["", f"<blockquote>{esc(clip(caption, 500))}</blockquote>"]
    return "\n".join(lines)[:CAPTION_LIMIT]


def deleted_batch_card(rows: Sequence[Mapping[str, Any]], tz: tzinfo) -> str:
    timestamps = [int(row["timestamp"]) for row in rows]
    when = fmt_range(min(timestamps), max(timestamps), tz)
    chat = esc(rows[0].get("chat_title") or "Личный чат")
    items = []
    for index, row in enumerate(rows[:10], start=1):
        sender = esc(clip(row.get("sender_name") or "Пользователь", 40))
        items.append(f"<b>{index}.</b> <i>{sender}:</i> {preview(row)}")
    if len(rows) > 10:
        items.append(f"<i>…и ещё {len(rows) - 10}</i>")
    body = "\n".join(items)
    return (
        f"🗑 <b>Удалено сообщений: {len(rows)}</b>\n"
        f"<i>💬 {chat}  ·  🕒 {when}</i>\n"
        f"\n"
        f"<blockquote>{clip(body, 2500)}</blockquote>"
    )[:CARD_LIMIT]


def edit_card(
    row: Mapping[str, Any],
    old_text: str | None,
    new_text: str | None,
    tz: tzinfo,
) -> str:
    label = media_label(row.get("content_type") or "text")
    before = esc(clip(old_text or "", 900)) or f"<i>{label} без подписи</i>"
    if (new_text or "") == (old_text or ""):
        after = f"<i>{label}: изменилось вложение</i>"
    else:
        after = esc(clip(new_text or "", 900)) or "<i>текст удалён</i>"
    return (
        f"✏️ <b>Сообщение изменено</b>\n"
        f"<i>{_meta(row, tz)}</i>\n"
        f"\n"
        f"<b>Было</b>\n"
        f"<blockquote>{before}</blockquote>\n"
        f"\n"
        f"<b>Стало</b>\n"
        f"<blockquote>{after}</blockquote>"
    )[:CARD_LIMIT]
