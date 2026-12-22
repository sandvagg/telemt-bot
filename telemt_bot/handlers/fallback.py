import logging

from aiogram import Router, types

router = Router()


@router.callback_query()
async def catch_all_callback(callback: types.CallbackQuery):
    logging.warning(f"Unhandled callback: {callback.data}")
    await callback.answer("⚠️ Unknown command", show_alert=True)
