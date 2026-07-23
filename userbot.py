"""Обёртки над Telethon: вход в аккаунт (userbot) и создание клиента для рассылки.

Вход идёт через Mini App (веб-форму), а не через чат: код вводится в форму и
уходит на сервер напрямую — поэтому Telegram не считает его «сообщённым» и не
блокирует вход. Логика та же (phone → code → 2FA), меняется только место ввода.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from telethon import TelegramClient
from telethon.sessions import StringSession

from config import API_HASH, API_ID


@dataclass
class PendingLogin:
    """Промежуточное состояние входа: клиент подключён и ждёт код/пароль."""
    client: TelegramClient
    phone: str
    phone_code_hash: str = ""
    password_needed: bool = False


# Незавершённые входы, по user_id владельца (из Telegram initData Mini App)
_pending: dict[int, PendingLogin] = {}


def new_client(session: str = "") -> TelegramClient:
    """Создаёт Telethon-клиент из строковой сессии (пустая = новый вход)."""
    return TelegramClient(StringSession(session), API_ID, API_HASH)


async def start_login(user_id: int, phone: str) -> None:
    """Подключается и запрашивает код подтверждения на телефон."""
    await cancel_login(user_id)  # закрыть прежнюю незавершённую попытку, если была
    client = new_client()
    await client.connect()
    sent = await client.send_code_request(phone)
    _pending[user_id] = PendingLogin(
        client=client, phone=phone, phone_code_hash=sent.phone_code_hash
    )


async def submit_code(user_id: int, code: str) -> str:
    """Отправляет код. Возвращает 'ok', 'password' (нужна 2FA) или 'error:...'."""
    from telethon.errors import (
        PhoneCodeExpiredError,
        PhoneCodeInvalidError,
        SessionPasswordNeededError,
    )

    pending = _pending.get(user_id)
    if not pending:
        return "error:Сессия входа потеряна, начните заново."
    try:
        await pending.client.sign_in(
            phone=pending.phone,
            code=code,
            phone_code_hash=pending.phone_code_hash,
        )
        return "ok"
    except SessionPasswordNeededError:
        pending.password_needed = True
        return "password"
    except PhoneCodeInvalidError:
        return "error:Неверный код, попробуйте ещё раз."
    except PhoneCodeExpiredError:
        return "error:Код истёк, начните добавление заново."


async def submit_password(user_id: int, password: str) -> str:
    """Отправляет пароль 2FA. Возвращает 'ok' или 'error:...'."""
    from telethon.errors import PasswordHashInvalidError

    pending = _pending.get(user_id)
    if not pending:
        return "error:Сессия входа потеряна, начните заново."
    try:
        await pending.client.sign_in(password=password)
        return "ok"
    except PasswordHashInvalidError:
        return "error:Неверный пароль, попробуйте ещё раз."


def has_pending(user_id: int) -> bool:
    return user_id in _pending


async def finalize_login(user_id: int) -> tuple[str, str, str]:
    """Сохраняет сессию, отключает клиент. Возвращает (session, phone, имя аккаунта)."""
    pending = _pending.pop(user_id)
    client = pending.client
    first_name = ""
    phone = pending.phone
    try:
        me = await client.get_me()
        if me:
            first_name = me.first_name or me.username or ""
            if me.phone:
                phone = "+" + me.phone
    except Exception:
        pass
    session = client.session.save()
    await client.disconnect()
    return session, phone, first_name


async def cancel_login(user_id: int) -> None:
    pending = _pending.pop(user_id, None)
    if pending:
        try:
            await pending.client.disconnect()
        except Exception:
            pass


def _normalize_ref(ref: str):
    """Приводит ссылку/username/id к виду, понятному Telethon."""
    ref = ref.strip()
    # t.me/joinchat и +invite не резолвятся как обычная сущность — оставляем строкой
    if ref.startswith("https://t.me/") or ref.startswith("t.me/"):
        ref = ref.split("t.me/", 1)[1]
        ref = "@" + ref if not ref.startswith(("+", "joinchat/")) else ref
        return ref
    # Числовой id (в т.ч. -100...)
    try:
        return int(ref)
    except ValueError:
        return ref if ref.startswith("@") else "@" + ref


async def resolve_title(session: str, ref: str) -> Optional[str]:
    """Пробует получить человекочитаемое название чата при добавлении."""
    client = new_client(session)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return None
        entity = await client.get_entity(_normalize_ref(ref))
        return getattr(entity, "title", None) or getattr(entity, "username", None)
    except Exception:
        return None
    finally:
        await client.disconnect()
