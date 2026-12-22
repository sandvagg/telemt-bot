from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .. import api
from ..keyboards import MainCB, get_main_menu
from ..ui import safe_answer_error, safe_edit
from ..utils import admin_only, safe_get

router = Router()


@router.message(Command("start"))
@admin_only
async def cmd_start(message: types.Message):
    await message.answer("⚙️ <b>Telemt Manager</b>\nChoose an action:", parse_mode="HTML", reply_markup=get_main_menu())


@router.callback_query(MainCB.filter(F.action == "menu"))
@admin_only
async def nav_menu(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await safe_edit(callback.message, "⚙️ <b>Main menu</b>\nChoose an action:", reply_markup=get_main_menu())


@router.callback_query(MainCB.filter(F.action == "help"))
@admin_only
async def cb_help(callback: types.CallbackQuery):
    await callback.answer()
    text = (
        "📘 <b>Command help</b>\n\n"
        "• /start — main menu\n"
        "• Status — server state\n"
        "• Users — user management\n"
        "• Create — add a user\n"
        "• Data centers — MTProto DC status\n"
        "• Events — view logs\n\n"
    )
    await safe_edit(callback.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Menu", callback_data=MainCB(action="menu").pack())]
    ]))


@router.message(Command("cancel"))
@admin_only
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Cancelled.", reply_markup=get_main_menu())


@router.callback_query(MainCB.filter(F.action == "status"))
@admin_only
async def cb_status(callback: types.CallbackQuery):
    await callback.answer("⏳ Loading...")
    health = await api.telemt_request("GET", "/health")
    stats = await api.telemt_request("GET", "/stats/summary")

    if health.get("ok") and stats.get("ok"):
        d = stats.get("data") or {}
        uptime = float(safe_get(d, "uptime_seconds", 0) or 0) / 3600.0
        text = (
            f"📊 <b>Server status</b>\n\n"
            f"🟢 Status: {((health.get('data') or {}).get('status', 'unknown'))}\n"
            f"⏱ Uptime: {uptime:.1f} h\n"
            f"🔗 Connections: {safe_get(d, 'connections_total', 0)}\n"
            f"👥 Users: {safe_get(d, 'configured_users', 0)}"
        )
        await safe_edit(callback.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Refresh", callback_data=MainCB(action="status").pack()),
             InlineKeyboardButton(text="↩️ Menu", callback_data=MainCB(action="menu").pack())]
        ]))
    else:
        error = health.get('error', stats.get('error', {}))
        await safe_answer_error(callback, error, MainCB(action="menu"))
