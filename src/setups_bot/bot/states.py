from aiogram.fsm.state import State, StatesGroup


class Wizard(StatesGroup):
    agent = State()
    map = State()
    media = State()
    description = State()
    tags = State()
    confirm = State()


class Rejecting(StatesGroup):
    reason = State()
