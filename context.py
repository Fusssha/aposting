"""Выбранный сейчас аккаунт для каждого пользователя управляющего бота.

Процесс один, поэтому храним в памяти. Если аккаунт удалён/не выбран — None.
"""
from __future__ import annotations

_current: dict[int, int] = {}


def set_current(user_id: int, account_id: int) -> None:
    _current[user_id] = account_id


def get_current(user_id: int) -> int | None:
    return _current.get(user_id)


def clear_current(user_id: int) -> None:
    _current.pop(user_id, None)
