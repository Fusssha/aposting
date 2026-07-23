"""Мелкие помощники: извлечение HTML из сообщения, безопасное редактирование."""
from __future__ import annotations

from typing import Optional

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from aiogram.utils.text_decorations import html_decoration


def message_to_html(message: Message) -> str:
    """Возвращает текст/подпись сообщения как HTML, сохраняя всё форматирование.

    Работает и для обычного текста, и для подписи к фото/файлу. Поддерживает
    жирный, курсив, подчёркнутый, зачёркнутый, моно, ссылки, спойлеры и цитаты
    (blockquote) — ровно то, что вы применили в своём клиенте Telegram.
    """
    if message.text is not None:
        return html_decoration.unparse(message.text, message.entities or [])
    if message.caption is not None:
        return html_decoration.unparse(message.caption, message.caption_entities or [])
    return ""


async def safe_edit(
    cq: CallbackQuery,
    text: str,
    reply_markup=None,
    disable_web_page_preview: bool = True,
) -> None:
    """Редактирует сообщение под кнопкой, гасит ошибку 'message is not modified'."""
    try:
        await cq.message.edit_text(
            text,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
    except TelegramBadRequest as e:
        if "message is not modified" in str(e):
            await cq.answer()
        elif "no text in the message" in str(e) or "message can't be edited" in str(e):
            # Под сообщением было фото/медиа — шлём новое
            await cq.message.answer(
                text, reply_markup=reply_markup,
                disable_web_page_preview=disable_web_page_preview,
            )
        else:
            raise
