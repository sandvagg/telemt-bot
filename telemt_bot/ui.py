import logging
from typing import Optional, Union

from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


async def safe_edit(
    message: types.Message,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: str = "HTML"
):
    try:
        await message.edit_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
    except TelegramBadRequest as e:
        s = str(e).lower()
        if "message is not modified" in s:
            return
        if any(x in s for x in ["message to edit not found", "message can't be edited"]):
            logging.warning(f"Edit failed, fallback send: {e}")
            await message.answer(text, parse_mode=parse_mode, reply_markup=reply_markup)
            return
        raise


async def safe_answer_error(
    target: Union[types.Message, types.CallbackQuery],
    error: Union[str, dict],
    back_action: Optional[CallbackData] = None
):
    if isinstance(error, dict):
        error = error.get("message", str(error))

    text = f"❌ <b>Error</b>\n\n<code>{error}</code>"
    kb = None
    if back_action:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Back", callback_data=back_action.pack())]
        ])

    if isinstance(target, types.CallbackQuery):
        await safe_edit(target.message, text, reply_markup=kb)
    else:
        await target.answer(text, parse_mode="HTML", reply_markup=kb)
