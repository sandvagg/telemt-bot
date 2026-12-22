from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from . import config
from .formatting import format_datetime, format_traffic
from .utils import safe_get


class MainCB(CallbackData, prefix="main"):
    action: str


class UserCB(CallbackData, prefix="user"):
    action: str
    username: str = ""
    page: int = 0


class EditUserCB(CallbackData, prefix="edit"):
    action: str          # settings, edit, apply, cancel
    username: str = ""
    field: str = ""      # quota, ips, expiry


class DcCB(CallbackData, prefix="dc"):
    action: str          # list


class EventsCB(CallbackData, prefix="events"):
    action: str          # list, filter
    filter_type: str = "all"
    page: int = 0


def kb_cancel_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Cancel", callback_data="create:cancel")]
    ])


def kb_cancel_edit(username: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Cancel", callback_data=EditUserCB(action="cancel", username=username).pack())]
    ])


def get_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Status", callback_data=MainCB(action="status").pack()),
         InlineKeyboardButton(text="👥 Users", callback_data=UserCB(action="list", page=0).pack())],
        [InlineKeyboardButton(text="➕ Create", callback_data=MainCB(action="create").pack()),
         InlineKeyboardButton(text="🌍 Data centers", callback_data=DcCB(action="list").pack())],
        [InlineKeyboardButton(text="📋 Events", callback_data=EventsCB(action="list", filter_type="all", page=0).pack()),
         InlineKeyboardButton(text="❓ Help", callback_data=MainCB(action="help").pack())]
    ])


def get_user_list_keyboard(users: list, page: int, total: int) -> InlineKeyboardMarkup:
    page_size = config.BOT_PAGE_SIZE
    max_page = max(0, (total - 1) // page_size)
    page = max(0, min(page, max_page))

    start, end = page * page_size, (page + 1) * page_size
    batch = users[start:end]
    kb = []

    for u in batch:
        name = u.get("username", "")
        if not name:
            continue

        conns = safe_get(u, "current_connections", 0)
        kb.append([InlineKeyboardButton(
            text=f"👤 {name} ({conns}🔗)",
            callback_data=UserCB(action="detail", username=name, page=page).pack()
        )])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️ Back", callback_data=UserCB(action="list", page=page-1).pack()))
    if end < total:
        nav.append(InlineKeyboardButton(text="Next ▶️", callback_data=UserCB(action="list", page=page+1).pack()))
    if nav:
        kb.append(nav)

    kb.append([InlineKeyboardButton(text="↩️ Main menu", callback_data=MainCB(action="menu").pack())])
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_user_settings_keyboard(username: str, user_data: dict) -> InlineKeyboardMarkup:
    kb = []

    quota = int(safe_get(user_data, "data_quota_bytes", 0) or 0)
    octets = int(safe_get(user_data, "total_octets", 0) or 0)
    quota_text = f"💾 Quota: {format_traffic(octets)}/{format_traffic(quota) if quota > 0 else '∞'}"
    kb.append([InlineKeyboardButton(text=quota_text, callback_data=EditUserCB(action="edit", username=username, field="quota").pack())])

    max_ips = int(safe_get(user_data, "max_unique_ips", 0) or 0)
    active_ips = int(safe_get(user_data, "active_unique_ips", 0) or 0)
    ip_text = f"🌐 IP limit: {active_ips}/{max_ips if max_ips > 0 else '∞'}"
    kb.append([InlineKeyboardButton(text=ip_text, callback_data=EditUserCB(action="edit", username=username, field="ips").pack())])

    exp = user_data.get("expiration_rfc3339")
    exp_text = f"⏰ Expires: {format_datetime(exp)}" if exp else "⏰ Expiry: ∞"
    kb.append([InlineKeyboardButton(text=exp_text, callback_data=EditUserCB(action="edit", username=username, field="expiry").pack())])

    kb.append([InlineKeyboardButton(text="↩️ Back", callback_data=UserCB(action="detail", username=username).pack())])
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_confirm_keyboard(action: str, username: str, confirm_text: str = "✅ Confirm") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=confirm_text, callback_data=UserCB(action=action, username=username).pack()),
         InlineKeyboardButton(text="❌ Cancel", callback_data=UserCB(action="detail", username=username).pack())]
    ])


def get_dc_status_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Refresh", callback_data=DcCB(action="list").pack())],
        [InlineKeyboardButton(text="↩️ Back", callback_data=MainCB(action="menu").pack())]
    ])


def get_events_keyboard(filter_type: str, page: int, total_pages: int) -> InlineKeyboardMarkup:
    kb = []

    filters = [("All", "all"), ("❌ Errors", "errors"), ("✅ Connections", "connections"), ("🔄 Rotations", "rotations")]
    row = []
    for label, ftype in filters:
        text = f"[{label}]" if ftype == filter_type else label
        row.append(InlineKeyboardButton(text=text, callback_data=EventsCB(action="filter", filter_type=ftype, page=0).pack()))
    kb.append(row[:2])
    kb.append(row[2:])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=EventsCB(action="list", filter_type=filter_type, page=page-1).pack()))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=EventsCB(action="list", filter_type=filter_type, page=page+1).pack()))
    if nav:
        kb.append(nav)

    kb.append([
        InlineKeyboardButton(text="🔄 Refresh", callback_data=EventsCB(action="list", filter_type=filter_type, page=page).pack()),
        InlineKeyboardButton(text="↩️ Back", callback_data=MainCB(action="menu").pack())
    ])
    return InlineKeyboardMarkup(inline_keyboard=kb)
