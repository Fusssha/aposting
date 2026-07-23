"""Инлайн-клавиатуры. Callback data — простые строки с префиксами вида 'acc:5'."""
from __future__ import annotations

from typing import Any

from aiogram.types import InlineKeyboardMarkup, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu(has_account: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="👤 Аккаунты", callback_data="menu:accounts")
    if has_account:
        kb.button(text="💬 Чаты", callback_data="menu:chats")
        kb.button(text="📝 Сообщения", callback_data="menu:templates")
        kb.button(text="⚙️ Настройки", callback_data="menu:settings")
        kb.button(text="🚀 Рассылка", callback_data="menu:broadcast")
    kb.adjust(1, 2, 1, 1)
    return kb.as_markup()


def back_button(target: str = "menu:main") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data=target)
    return kb.as_markup()


def accounts_menu(
    accounts: list[dict[str, Any]], current_id: int | None, webapp_url: str = ""
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for a in accounts:
        mark = "✅ " if a["id"] == current_id else ""
        kb.button(
            text=f"{mark}{a['name']} ({a['phone']})",
            callback_data=f"acc:pick:{a['id']}",
        )
    # Кнопка открывает Mini App (веб-форму входа). Без настроенного URL — подсказка.
    if webapp_url:
        kb.button(
            text="➕ Добавить аккаунт",
            web_app=WebAppInfo(url=webapp_url),
        )
    else:
        kb.button(text="➕ Добавить аккаунт", callback_data="acc:add:info")
    kb.button(text="⬅️ Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def account_card(account_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🗑 Удалить аккаунт", callback_data=f"acc:del:{account_id}")
    kb.button(text="⬅️ К аккаунтам", callback_data="menu:accounts")
    kb.adjust(1)
    return kb.as_markup()


def chats_menu(chats: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for c in chats:
        state = "🟢" if c["enabled"] else "⚪️"
        title = c["title"] or c["ref"]
        kb.button(text=f"{state} {title}", callback_data=f"chat:toggle:{c['id']}")
        kb.button(text="🗑", callback_data=f"chat:del:{c['id']}")
    kb.button(text="➕ Добавить чат", callback_data="chat:add")
    kb.button(text="⬅️ Назад", callback_data="menu:main")
    # По две кнопки на строку для каждого чата, потом действия в один столбец
    layout = [2] * len(chats) + [1, 1]
    kb.adjust(*layout)
    return kb.as_markup()


def templates_menu(
    templates: list[dict[str, Any]], default_id: int | None = None
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for t in templates:
        icon = "🖼" if t["media_path"] else "📄"
        star = "⭐ " if t["id"] == default_id else ""
        kb.button(text=f"{star}{icon} {t['name']}", callback_data=f"tpl:view:{t['id']}")
    kb.button(text="➕ Новое сообщение", callback_data="tpl:add")
    kb.button(text="⬅️ Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def template_card(template_id: int, is_default: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🚀 Разослать это", callback_data=f"bc:start:{template_id}")
    if is_default:
        kb.button(text="⭐ Сообщение рассылки (выбрано)", callback_data="noop")
    else:
        kb.button(text="⭐ Сделать сообщением рассылки", callback_data=f"tpl:default:{template_id}")
    kb.button(text="🗑 Удалить", callback_data=f"tpl:del:{template_id}")
    kb.button(text="⬅️ К сообщениям", callback_data="menu:templates")
    kb.adjust(1)
    return kb.as_markup()


def settings_menu(settings: dict[str, Any]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    preview = "вкл" if settings["link_preview"] else "выкл"
    kb.button(
        text=f"⏱ Задержка: {settings['delay_min']:g}–{settings['delay_max']:g} c",
        callback_data="set:delay",
    )
    kb.button(text=f"🔗 Превью ссылок: {preview}", callback_data="set:preview")
    kb.button(text="⬅️ Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def broadcast_menu(
    templates: list[dict[str, Any]], ready_accounts: int
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if ready_accounts:
        kb.button(
            text=f"🚀 Со всех аккаунтов ({ready_accounts})",
            callback_data="bc:all",
        )
    kb.button(text="— или с активного аккаунта —", callback_data="noop")
    for t in templates:
        icon = "🖼" if t["media_path"] else "📄"
        kb.button(text=f"{icon} {t['name']}", callback_data=f"bc:start:{t['id']}")
    kb.button(text="⬅️ Назад", callback_data="menu:main")
    kb.adjust(1)
    return kb.as_markup()


def broadcast_confirm(template_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Запустить", callback_data=f"bc:go:{template_id}")
    kb.button(text="✖️ Отмена", callback_data="menu:main")
    kb.adjust(2)
    return kb.as_markup()


def broadcast_all_confirm() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Запустить со всех", callback_data="bc:allgo")
    kb.button(text="✖️ Отмена", callback_data="menu:main")
    kb.adjust(2)
    return kb.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✖️ Отмена", callback_data="fsm:cancel")
    return kb.as_markup()
