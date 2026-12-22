from datetime import datetime

from aiogram.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup
from dateutil import parser as dateparser
from dateutil.tz import tzlocal

from .formatting import format_datetime, format_progress_bar, format_traffic
from .keyboards import EditUserCB, UserCB
from .links import build_web_link
from .utils import safe_get


def build_user_detail_view(user_data: dict, page: int = 0):
    u = user_data or {}
    username = u.get("username") or ""
    links = u.get("links", {}) or {}
    proxy_link = (links.get("tls") or [None])[0]
    web_link = build_web_link(u)
    enabled = bool(u.get("enabled", True))

    text = f"👤 <b>{username}</b>\n\n"
    text += f"🚦 Status: {'🟢 Enabled' if enabled else '🔴 Disabled'}\n"
    text += f"🔗 Connections: {safe_get(u, 'current_connections', 0)}\n"

    active_ips = int(safe_get(u, 'active_unique_ips', 0) or 0)
    max_ips = int(safe_get(u, 'max_unique_ips', 0) or 0)
    if max_ips > 0:
        warning = " ⚠️" if active_ips / max_ips >= 0.8 else ""
        text += f"🌐 Unique IPs: {active_ips}/{max_ips}{warning}\n"
    else:
        text += f"🌐 Unique IPs: {active_ips}/∞\n"

    octets = int(safe_get(u, 'total_octets', 0) or 0)
    quota = int(safe_get(u, 'data_quota_bytes', 0) or 0)
    if quota > 0:
        progress = format_progress_bar(octets, quota)
        quota_status = " 🔴" if octets >= quota else ""
        text += f"💾 Traffic: {format_traffic(octets)}/{format_traffic(quota)}\n"
        text += f"    {progress}{quota_status}\n"
    else:
        text += f"💾 Traffic: {format_traffic(octets)}/∞\n"

    exp = u.get("expiration_rfc3339")
    if exp:
        exp_str = format_datetime(exp)
        try:
            if dateparser.isoparse(exp) < datetime.now(tzlocal()):
                exp_str += " ⛔"
        except Exception:
            pass
        text += f"⏰ Expires: {exp_str}\n"

    text += f"📡 Updated: {datetime.now().strftime('%H:%M')}\n"

    kb = []
    if proxy_link:
        kb.append([InlineKeyboardButton(text="📋 Copy link", copy_text=CopyTextButton(text=proxy_link))])
    if web_link:
        kb.append([InlineKeyboardButton(text="🌐 Copy WEB link", copy_text=CopyTextButton(text=web_link))])

    kb.append([InlineKeyboardButton(text="⚙️ Settings", callback_data=EditUserCB(action="settings", username=username).pack())])
    toggle_action = "disable" if enabled else "enable"
    toggle_text = "⏸ Disable" if enabled else "▶️ Enable"
    kb.append([
        InlineKeyboardButton(text=toggle_text, callback_data=UserCB(action=toggle_action, username=username, page=page).pack()),
        InlineKeyboardButton(text="🔄 Rotate secret", callback_data=UserCB(action="rotate_confirm", username=username, page=page).pack()),
    ])
    kb.append([
        InlineKeyboardButton(text="♻️ Reset quota", callback_data=UserCB(action="reset_quota_confirm", username=username, page=page).pack()),
        InlineKeyboardButton(text="🗑️ Delete", callback_data=UserCB(action="delete_confirm", username=username, page=page).pack()),
    ])
    kb.append([
        InlineKeyboardButton(text="🔄 Refresh", callback_data=UserCB(action="detail", username=username, page=page).pack()),
    ])
    kb.append([InlineKeyboardButton(text="↩️ Back to list", callback_data=UserCB(action="list", page=page).pack())])
    return text, InlineKeyboardMarkup(inline_keyboard=kb)
