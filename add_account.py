"""Локальное добавление аккаунта БЕЗ веб-хостинга — вход прямо в терминале.

Зачем: Telegram блокирует код, только если его ввести в переписке Telegram.
Код, введённый в терминал, не блокируется — это обычный вход Telethon.

Запуск:
    .venv/bin/python add_account.py

Скрипт спросит ваш Telegram id (кому в боте принадлежит аккаунт), номер, код и
пароль 2FA (если включён), затем сохранит сессию в ту же базу, что и бот. После
этого управляйте аккаунтом через бота: чаты, сообщения, рассылка.
"""
from __future__ import annotations

import asyncio
from getpass import getpass

from telethon import TelegramClient
from telethon.errors import (
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.sessions import StringSession

import config
import db

BANNER = r"""
   ___    ____           __  _
  / _ |  / __ \___  ___ / /_(_)__  ___ _
 / __ | / /_/ / _ \(_-</ __/ / _ \/ _ `/
/_/ |_|/ .___/\___/___/\__/_/_//_/\_, /
      /_/    локальное добавление /___/  аккаунта (без веба)
"""


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nОтменено.")
        raise SystemExit(1)


async def main() -> None:
    if not config.API_ID or not config.API_HASH:
        raise SystemExit("В .env не заданы API_ID / API_HASH. Заполните и повторите.")
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    await db.init()

    print(BANNER)
    print("Код будет введён в этом терминале — Telegram такой вход не блокирует.\n")

    owner_raw = _ask("Ваш Telegram id (кому в боте принадлежит аккаунт): ")
    if not owner_raw.lstrip("-").isdigit():
        raise SystemExit("Telegram id — это число. Узнать можно у @userinfobot.")
    owner_id = int(owner_raw)

    phone = _ask("Номер телефона (+79991234567): ").replace(" ", "")
    if not phone.startswith("+") or not phone[1:].isdigit():
        raise SystemExit("Номер нужен в формате +79991234567.")

    client = TelegramClient(StringSession(), config.API_ID, config.API_HASH)
    await client.connect()
    try:
        sent = await client.send_code_request(phone)
        print("→ Код отправлен в приложение Telegram на этот номер.")
        code = _ask("Код из Telegram: ").replace(" ", "")
        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
        except SessionPasswordNeededError:
            print("→ Включена двухэтапная проверка.")
            pwd = getpass("Пароль 2FA (ввод скрыт): ")
            await client.sign_in(password=pwd)
        except PhoneCodeInvalidError:
            raise SystemExit("Неверный код. Запустите скрипт заново.")
        except PhoneCodeExpiredError:
            raise SystemExit("Код истёк. Запустите скрипт заново.")

        me = await client.get_me()
        default_name = me.first_name or me.username or "Аккаунт"
        acc_phone = "+" + me.phone if me.phone else phone
        name = _ask(f"Название аккаунта [{default_name}]: ") or default_name
        session = client.session.save()
    finally:
        await client.disconnect()

    account_id = await db.add_account(owner_id, name, acc_phone, session)
    print(
        f"\n✅ Готово. Аккаунт «{name}» ({acc_phone}) сохранён "
        f"(id={account_id}, владелец={owner_id}).\n"
        "Откройте бота, раздел «Аккаунты» — он там. Дальше: чаты, сообщения, рассылка."
    )


if __name__ == "__main__":
    asyncio.run(main())
