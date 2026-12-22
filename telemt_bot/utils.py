import inspect
from functools import wraps
from typing import Union

from aiogram import types

from . import config


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS


def admin_only(func):
    """DI-safe decorator for aiogram v3: filters kwargs by signature."""
    sig = inspect.signature(func)

    @wraps(func)
    async def wrapper(event, *args, **kwargs):
        user_id = event.from_user.id
        if not is_admin(user_id):
            if isinstance(event, types.CallbackQuery):
                await event.answer("🔒 Access denied", show_alert=True)
            else:
                await event.answer("🔒 Access denied.")
            return
        filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
        return await func(event, *args, **filtered)

    return wrapper


def safe_get(data: dict, key: str, default: Union[int, str, None] = None) -> Union[int, str, None]:
    value = data.get(key, default)
    if isinstance(default, int) and value is None:
        return 0
    return value
