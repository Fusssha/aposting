"""Точка входа: поднимает управляющий бот, ограничивает доступ по admin id."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

import config
import db
from handlers import build_router
from web import start_web

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("tgcaster")


class AccessMiddleware(BaseMiddleware):
    """Публичный бот: пускаем всех, но только в личных чатах.

    Каждый пользователь — отдельный владелец своих аккаунтов/чатов/сообщений.
    Групповые апдейты игнорируем, чтобы бот не действовал в чужих группах.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None or user.is_bot:
            return None
        if config.PRIVATE_ONLY:
            chat = data.get("event_chat")
            if chat is not None and chat.type != "private":
                return None
        return await handler(event, data)


async def main() -> None:
    config.validate()
    await db.init()

    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.outer_middleware(AccessMiddleware())
    dp.include_router(build_router())

    me = await bot.get_me()
    log.info("Бот запущен (публичный): @%s", me.username)

    # Веб-сервер Mini App (форма добавления аккаунта) — в том же процессе.
    web_runner = await start_web(bot)
    if config.WEBAPP_URL:
        log.info("Mini App доступен по адресу: %s", config.WEBAPP_URL)
    else:
        log.warning(
            "WEBAPP_URL не задан — кнопка добавления аккаунта попросит настроить Mini App. "
            "Укажите публичный HTTPS-адрес в .env."
        )

    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot)
    finally:
        await web_runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
