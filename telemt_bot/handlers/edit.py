from aiogram import F, Router, types
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .. import api
from ..formatting import format_edit_value, parse_edit_value
from ..keyboards import EditUserCB, MainCB, get_main_menu, get_user_settings_keyboard, kb_cancel_edit
from ..states import EditUser
from ..ui import safe_answer_error, safe_edit
from ..utils import admin_only

router = Router()


@router.callback_query(EditUserCB.filter(F.action == "cancel"), StateFilter("*"))
@admin_only
async def cb_cancel_edit(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("Cancelled")
    await state.clear()
    # return to settings
    resp = await api.telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), MainCB(action="menu"))
    u = resp.get("data") or {}
    await safe_edit(
        callback.message,
        f"⚙️ <b>Settings: {u.get('username', callback_data.username)}</b>\n\nTap a parameter:",
        reply_markup=get_user_settings_keyboard(callback_data.username, u)
    )


@router.callback_query(EditUserCB.filter(F.action == "settings"))
@admin_only
async def cb_user_settings(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("⏳ ...")
    await state.clear()

    resp = await api.telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await callback.answer("❌ User not found", show_alert=True)

    u = resp.get("data") or {}
    await safe_edit(
        callback.message,
        f"⚙️ <b>Settings: {u.get('username', callback_data.username)}</b>\n\nTap a parameter:",
        reply_markup=get_user_settings_keyboard(callback_data.username, u)
    )


@router.callback_query(EditUserCB.filter(F.action == "edit"))
@admin_only
async def cb_edit_field(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer()

    examples = {
        "quota": "Enter quota: <code>10GB</code>, <code>500MB</code>, <code>1.5TB</code>, <code>0</code>, <code>∞</code>",
        "ips": "Enter IP limit: <code>0..100</code> (0/∞ = unlimited)",
        "expiry": "Enter expiry: <code>2024-12-31 23:59</code>, <code>+7d</code>, <code>+1m</code>, <code>∞</code>"
    }

    await state.clear()
    await state.update_data(username=callback_data.username, field=callback_data.field)
    await state.set_state(EditUser.waiting_value)

    await safe_edit(
        callback.message,
        f"✏️ <b>Edit</b>\n\n{examples.get(callback_data.field, 'Enter a value:')}",
        reply_markup=kb_cancel_edit(callback_data.username)
    )


@router.message(EditUser.waiting_value)
@admin_only
async def process_edit_value(message: types.Message, state: FSMContext):
    value_text = (message.text or "").strip()

    data = await state.get_data()
    username = data.get("username", "")
    field = data.get("field", "")

    api_field, api_value, error = parse_edit_value(field, value_text)

    if error:
        await message.answer(error, parse_mode="HTML", reply_markup=kb_cancel_edit(username))
        return

    # preview
    resp = await api.telemt_request("GET", f"/users/{username}")
    if not resp.get("ok"):
        await state.clear()
        return await message.answer("❌ User not found", reply_markup=get_main_menu())

    old_value = (resp.get("data") or {}).get(api_field)
    old_str = format_edit_value(field, old_value)
    new_str = format_edit_value(field, api_value)

    await state.update_data(api_field=api_field, api_value=api_value)

    await message.answer(
        f"📝 <b>Confirm</b>\n\n"
        f"User: <code>{username}</code>\n\n"
        f"Old: <b>{old_str}</b>\n"
        f"New: <b>{new_str}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Apply", callback_data=EditUserCB(action="apply", username=username).pack()),
             InlineKeyboardButton(text="❌ Cancel", callback_data=EditUserCB(action="settings", username=username).pack())]
        ])
    )


@router.callback_query(EditUserCB.filter(F.action == "apply"))
@admin_only
async def cb_apply_edit(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("⏳ Applying...")

    data = await state.get_data()
    api_field, api_value = data.get("api_field"), data.get("api_value")
    if not api_field:
        await state.clear()
        return await callback.answer("❌ No data", show_alert=True)

    resp = await api.update_user_field(callback_data.username, api_field, api_value)
    await state.clear()

    if resp.get("ok"):
        u = resp.get("data") or {}
        await safe_edit(
            callback.message,
            f"✅ Changes applied\n\n⚙️ <b>Settings: {callback_data.username}</b>\n\nTap a parameter:",
            reply_markup=get_user_settings_keyboard(callback_data.username, u) if u else None
        )
    else:
        await safe_answer_error(callback, resp.get("error"), EditUserCB(action="settings", username=callback_data.username))
