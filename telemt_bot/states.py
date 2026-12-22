from aiogram.fsm.state import State, StatesGroup


class CreateUser(StatesGroup):
    name = State()
    secret_type = State()
    custom_secret = State()


class EditUser(StatesGroup):
    waiting_value = State()
