import re
import secrets

from aiogram import F, Router, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup

from .. import api
from ..keyboards import MainCB, get_main_menu, kb_cancel_to_menu
from ..states import CreateUser
from ..ui import safe_edit
from ..utils import admin_only

router = Router()


@router.callback_query(F.data == "create:cancel", StateFilter("*"))
@admin_only
async def cb_cancel_create(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer("Cancelled")
    await state.clear()
    await safe_edit(callback.message, "⚙️ <b>Main menu</b>\nChoose an action:", reply_markup=get_main_menu())


@router.callback_query(MainCB.filter(F.action == "create"))
@admin_only
async def start_create_callback(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await safe_edit(
        callback.message,
        "📝 <b>Create user</b>\n\nEnter a name (letters, digits, _.-):",
        reply_markup=kb_cancel_to_menu()
    )
    await state.set_state(CreateUser.name)


@router.message(Command("create"))
@admin_only
async def start_create_command(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📝 <b>Create user</b>\n\nEnter a name (letters, digits, _.-):",
        parse_mode="HTML",
        reply_markup=kb_cancel_to_menu()
    )
    await state.set_state(CreateUser.name)


@router.message(CreateUser.name)
@admin_only
async def create_name(message: types.Message, state: FSMContext):
    name = (message.text or "").strip()
    if not re.match(r"^[a-zA-Z0-9_.-]{1,64}$", name):
        await message.answer("❌ Name must be 1-64 characters (a-z, 0-9, _.-)", reply_markup=kb_cancel_to_menu())
        return

    await state.update_data(username=name)
    await message.answer(
        "🔑 Choose how to generate the secret:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔑 Generate automatically", callback_data="secret:auto")],
            [InlineKeyboardButton(text="✏️ Enter custom (32 hex)", callback_data="secret:manual")],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="create:cancel")],
        ])
    )
    await state.set_state(CreateUser.secret_type)


@router.callback_query(F.data == "secret:auto")
@admin_only
async def create_auto_secret(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    username = data.get("username")
    if not username:
        await state.clear()
        return await safe_edit(callback.message, "Creation session expired.", reply_markup=get_main_menu())
    await perform_create(callback.message, username, secrets.token_hex(16), state)


@router.callback_query(F.data == "secret:manual")
@admin_only
async def create_manual_secret(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("✏️ Enter secret (32 hex characters):", reply_markup=kb_cancel_to_menu())
    await state.set_state(CreateUser.custom_secret)


@router.message(CreateUser.custom_secret)
@admin_only
async def create_custom_secret(message: types.Message, state: FSMContext):
    secret = (message.text or "").strip()
    if len(secret) != 32 or not re.match(r"^[0-9a-fA-F]{32}$", secret):
        await message.answer("❌ Secret must be exactly 32 hex characters (0-9, a-f)", reply_markup=kb_cancel_to_menu())
        return
    data = await state.get_data()
    username = data.get("username")
    if not username:
        await state.clear()
        return await message.answer("Creation session expired.", reply_markup=get_main_menu())
    await perform_create(message, username, secret.lower(), state)


async def perform_create(message: types.Message, username: str, secret: str, state: FSMContext):
    resp = await api.telemt_request("POST", "/users", {"username": username, "secret": secret})
    if resp.get("ok"):
        user = (resp.get("data") or {}).get("user") or {}
        link = ((user.get("links") or {}).get("tls") or [None])[0]
        text = f"✅ User <code>{username}</code> created!\n\n🔑 Secret: <code>{secret}</code>\n"

        kb = []
        if link:
            text += f"🔗 Link: <code>{link}</code>"
            kb.append([InlineKeyboardButton(text="📋 Copy link", copy_text=CopyTextButton(text=link))])

        kb.append([InlineKeyboardButton(text="↩️ Main menu", callback_data=MainCB(action="menu").pack())])
        await message.answer(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    else:
        err = (resp.get("error") or {}).get("message", "Unknown")
        await message.answer(
            f"❌ <b>Creation error</b>\n\n<code>{err}</code>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Try again", callback_data=MainCB(action="create").pack())],
                [InlineKeyboardButton(text="↩️ Main menu", callback_data=MainCB(action="menu").pack())]
            ])
        )
    await state.clear()
