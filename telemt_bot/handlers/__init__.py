from aiogram import Dispatcher

from . import create, dc, edit, events, fallback, menu, users


def register_handlers(dp: Dispatcher) -> None:
    dp.include_routers(
        menu.router,
        users.router,
        edit.router,
        create.router,
        dc.router,
        events.router,
        fallback.router,
    )
