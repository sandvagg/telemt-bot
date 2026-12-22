from aiogram import F, Router, types
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .. import api
from ..keyboards import MainCB, UserCB, get_user_list_keyboard
from ..ui import safe_answer_error, safe_edit
from ..utils import admin_only
from ..views import build_user_detail_view

router = Router()


@router.callback_query(UserCB.filter(F.action == "list"))
@admin_only
async def cb_users_list(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ ...")
    resp = await api.telemt_request("GET", "/users")
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), MainCB(action="menu"))

    users = resp.get("data") or []
    total = len(users)
    text = "📭 No users yet." if total == 0 else f"👥 <b>Users</b> ({total})\nPage {callback_data.page + 1}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Create", callback_data=MainCB(action="create").pack())],
        [InlineKeyboardButton(text="↩️ Menu", callback_data=MainCB(action="menu").pack())]
    ]) if total == 0 else get_user_list_keyboard(users, callback_data.page, total)

    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "detail"))
@admin_only
async def cb_user_detail(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ ...")
    resp = await api.telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await safe_answer_error(callback, "User not found", UserCB(action="list", page=callback_data.page))

    text, kb = build_user_detail_view(resp.get("data") or {}, callback_data.page)
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action.in_(["enable", "disable"])))
@admin_only
async def cb_toggle_user(callback: types.CallbackQuery, callback_data: UserCB):
    action = "enable" if callback_data.action == "enable" else "disable"
    await callback.answer("⏳ ...")
    resp = await api.set_user_enabled(callback_data.username, callback_data.action == "enable")
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    detail = await api.telemt_request("GET", f"/users/{callback_data.username}")
    if not detail.get("ok"):
        return await safe_answer_error(callback, detail.get("error"), UserCB(action="list", page=callback_data.page))
    text, kb = build_user_detail_view(detail.get("data") or {}, callback_data.page)
    await callback.answer(f"User {action}d")
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "rotate_confirm"))
@admin_only
async def cb_rotate_confirm(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⚠️ Confirm secret rotation")
    text = (
        "⚠️ <b>Rotate secret</b>\n\n"
        f"Generate a new secret for <code>{callback_data.username}</code>?\n"
        "Existing links will stop working."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔄 Rotate", callback_data=UserCB(action="rotate_exec", username=callback_data.username, page=callback_data.page).pack()),
            InlineKeyboardButton(text="❌ Cancel", callback_data=UserCB(action="detail", username=callback_data.username, page=callback_data.page).pack()),
        ]
    ])
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "rotate_exec"))
@admin_only
async def cb_rotate_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Rotating...")
    resp = await api.rotate_user_secret(callback_data.username)
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    data = resp.get("data") or {}
    new_secret = data.get("secret", "")
    user = data.get("user") or {}
    if not user:
        detail = await api.telemt_request("GET", f"/users/{callback_data.username}")
        user = detail.get("data") or {}
    text, kb = build_user_detail_view(user, callback_data.page)
    if new_secret:
        text = f"✅ Secret rotated for <code>{callback_data.username}</code>\n🔑 Secret: <code>{new_secret}</code>\n\n" + text
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "reset_quota_confirm"))
@admin_only
async def cb_reset_quota_confirm(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⚠️ Confirm quota reset")
    text = (
        "⚠️ <b>Reset quota</b>\n\n"
        f"Reset traffic usage for <code>{callback_data.username}</code>?"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="♻️ Reset", callback_data=UserCB(action="reset_quota_exec", username=callback_data.username, page=callback_data.page).pack()),
            InlineKeyboardButton(text="❌ Cancel", callback_data=UserCB(action="detail", username=callback_data.username, page=callback_data.page).pack()),
        ]
    ])
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "reset_quota_exec"))
@admin_only
async def cb_reset_quota_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Resetting...")
    resp = await api.reset_user_quota(callback_data.username)
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    detail = await api.telemt_request("GET", f"/users/{callback_data.username}")
    if not detail.get("ok"):
        return await safe_answer_error(callback, detail.get("error"), UserCB(action="list", page=callback_data.page))
    text, kb = build_user_detail_view(detail.get("data") or {}, callback_data.page)
    text = f"✅ Quota reset for <code>{callback_data.username}</code>\n\n" + text
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "delete_confirm"))
@admin_only
async def cb_delete_confirm(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⚠️ Confirm deletion")

    text = (
        "⚠️ <b>Delete user</b>\n\n"
        f"Delete <code>{callback_data.username}</code>?\n"
        "All data will be lost."
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🗑️ Delete",
                callback_data=UserCB(action="delete_exec", username=callback_data.username, page=callback_data.page).pack()
            ),
            InlineKeyboardButton(
                text="❌ Cancel",
                callback_data=UserCB(action="detail", username=callback_data.username, page=callback_data.page).pack()
            ),
        ]
    ])
    await safe_edit(callback.message, text, reply_markup=kb)


@router.callback_query(UserCB.filter(F.action == "delete_exec"))
@admin_only
async def cb_delete_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Deleting...")

    resp = await api.telemt_request("DELETE", f"/users/{callback_data.username}")
    if resp.get("ok"):
        await safe_edit(
            callback.message,
            f"✅ User <code>{callback_data.username}</code> deleted",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="↩️ Menu", callback_data=MainCB(action="menu").pack())]
            ])
        )
    else:
        err = (resp.get("error") or {}).get("message", "Unknown error")
        await safe_edit(
            callback.message,
            f"❌ Error:\n<code>{err}</code>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="↩️ Back", callback_data=UserCB(action="detail", username=callback_data.username, page=callback_data.page).pack())]
            ])
        )
