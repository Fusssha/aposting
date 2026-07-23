"""FSM-состояния диалогов."""
from aiogram.fsm.state import State, StatesGroup


class AddAccount(StatesGroup):
    phone = State()
    code = State()
    password = State()
    name = State()


class AddChat(StatesGroup):
    ref = State()


class AddTemplate(StatesGroup):
    name = State()
    content = State()


class SetDelay(StatesGroup):
    value = State()
