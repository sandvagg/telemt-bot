# =============================================================================
# Telemt Bot
# =============================================================================
import asyncio
import logging
import re
import secrets
import os
import inspect
from typing import Optional, Dict, Union
from functools import wraps
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

from dateutil import parser as dateparser
from dateutil.tz import tzlocal
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CopyTextButton
from aiogram.filters.callback_data import CallbackData
from aiogram.exceptions import TelegramBadRequest
from aiogram.client.session.aiohttp import AiohttpSession
import aiohttp

load_dotenv()

# ================
# Config
# ================
TELEMT_API_BASE = os.getenv("TELEMT_API_BASE", "http://127.0.0.1:9091")
AUTH_HEADER = os.getenv("TELEMT_API_AUTH_HEADER") or os.getenv("TELEMT_AUTH_HEADER", "")
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS_RAW = os.getenv("BOT_ADMIN_IDS", "")
DC_CACHE_TTL = int(os.getenv("DC_CACHE_TTL", "60"))
TELEMT_WEB_HOST = os.getenv("TELEMT_WEB_HOST", "").strip().rstrip("/")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
BOT_PAGE_SIZE = max(1, int(os.getenv("BOT_PAGE_SIZE", "8")))
EVENTS_PAGE_SIZE = max(1, int(os.getenv("EVENTS_PAGE_SIZE", "10")))

if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN is not set")

ADMIN_IDS = {int(x.strip()) for x in ADMIN_IDS_RAW.split(",") if x.strip()}
if not ADMIN_IDS:
    raise ValueError("❌ BOT_ADMIN_IDS is not set")

proxy_url = os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY")

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler()]
)

# ================
# Sessions
# ================
bot_session = AiohttpSession(timeout=60, proxy=proxy_url or None)
bot = Bot(token=BOT_TOKEN, session=bot_session)
dp = Dispatcher(storage=MemoryStorage())

_http_session: Optional[aiohttp.ClientSession] = None
_session_lock = asyncio.Lock()

_dc_cache: Optional[Dict] = None
_dc_cache_time: float = 0.0

async def get_http_session() -> aiohttp.ClientSession:
    global _http_session
    async with _session_lock:
        if _http_session is None or _http_session.closed:
            _http_session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    return _http_session

# ================
# Callback Factories
# ================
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

# ================
# API Client
# ================
async def telemt_request(method: str, path: str, json_data: Optional[dict] = None) -> dict:
    base = TELEMT_API_BASE.rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]

    if not path.startswith("/"):
        path = "/" + path
    if not path.startswith("/v1/"):
        path = "/v1" + path

    url = f"{base}{path}"
    headers = {"Content-Type": "application/json"}
    if AUTH_HEADER:
        headers["Authorization"] = AUTH_HEADER

    try:
        session = await get_http_session()
        kwargs = {"headers": headers}
        if json_data is not None:
            kwargs["json"] = json_data

        async with session.request(method.upper(), url, **kwargs) as resp:
            try:
                return await resp.json(content_type=None)
            except Exception:
                text = await resp.text()
                return {"ok": False, "error": {"code": "parse_error", "message": f"HTTP {resp.status}: {text[:200]}"}}

    except asyncio.TimeoutError:
        return {"ok": False, "error": {"code": "timeout", "message": "Request timeout"}}
    except aiohttp.ClientError as e:
        return {"ok": False, "error": {"code": "network_error", "message": str(e)}}

async def set_user_enabled(username: str, enabled: bool) -> dict:
    action = "enable" if enabled else "disable"
    return await telemt_request("POST", f"/users/{username}/{action}")

async def rotate_user_secret(username: str) -> dict:
    return await telemt_request("POST", f"/users/{username}/rotate-secret")

async def reset_user_quota(username: str) -> dict:
    return await telemt_request("POST", f"/users/{username}/reset-quota")

async def update_user_field(username: str, field: str, value: Union[int, str, None]) -> dict:
    return await telemt_request("PATCH", f"/users/{username}", {field: value})

# ================
# Helpers
# ================
def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

def admin_only(func):
    """
    DI-safe decorator for aiogram v3: filters kwargs by signature.
    """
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

def extract_user_secret(user_data: dict) -> Optional[str]:
    links = user_data.get("links") or {}
    for key in ("classic", "secure", "tls"):
        for link in links.get(key) or []:
            try:
                secret = (parse_qs(urlparse(link).query).get("secret") or [""])[0]
            except Exception:
                continue
            if key == "classic" and re.fullmatch(r"[0-9a-fA-F]{32}", secret):
                return secret
            if key == "secure" and secret.startswith("dd") and re.fullmatch(r"[0-9a-fA-F]{32}", secret[2:]):
                return secret[2:]
            if key == "tls" and secret.startswith("ee") and re.fullmatch(r"[0-9a-fA-F]{32}", secret[2:34]):
                return secret[2:34]
    return None

def build_web_link(user_data: dict) -> Optional[str]:
    if not TELEMT_WEB_HOST:
        return None
    raw_secret = extract_user_secret(user_data)
    if not raw_secret:
        return None
    return f"tg://webproxy?server={TELEMT_WEB_HOST}&secret=dd{raw_secret}"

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

def format_traffic(octets: int) -> str:
    octets = int(octets or 0)
    if octets == 0:
        return "0 B"
    gb = octets / 1e9
    return f"{gb:.2f} GB" if gb >= 1 else f"{octets / 1e6:.1f} MB"

def parse_quota_input(text: str) -> Optional[int]:
    text = text.strip().upper().replace(" ", "")
    if text in ["0", "∞", "INF", "UNLIMITED"]:
        return 0

    match = re.match(r"^([\d.]+)\s*(GB|MB|TB|G|M|T)?$", text)
    if not match:
        return None

    value = float(match.group(1))
    unit = match.group(2) or "GB"
    multipliers = {
        "TB": 1e12, "T": 1e12,
        "GB": 1e9,  "G": 1e9,
        "MB": 1e6,  "M": 1e6
    }
    return int(value * multipliers.get(unit, 1e9))

UNLIMITED_EXPIRY_INPUTS = {"0", "∞", "never", "unlimited", "inf"}

def is_unlimited_expiry_input(text: str) -> bool:
    return text.strip().lower() in UNLIMITED_EXPIRY_INPUTS

def parse_date_input(text: str) -> Optional[str]:
    text = text.strip()
    low = text.lower()

    if low in UNLIMITED_EXPIRY_INPUTS:
        return None

    rel_match = re.match(r"^\+(\d+)\s*([dm])$", low)
    if rel_match:
        value = int(rel_match.group(1))
        unit = rel_match.group(2)
        delta_map = {"d": timedelta(days=value), "m": timedelta(days=value*30)}
        future = datetime.now(tzlocal()) + delta_map.get(unit, timedelta())
        return future.isoformat()

    try:
        dt = dateparser.parse(text, fuzzy=True)
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tzlocal())
            if dt > datetime.now(tzlocal()):
                return dt.isoformat()
    except Exception:
        pass

    return None

def parse_edit_value(field: str, value_text: str):
    if field == "quota":
        api_value = parse_quota_input(value_text)
        if api_value is None:
            return "data_quota_bytes", None, "❌ Invalid quota format"
        return "data_quota_bytes", api_value, None

    if field == "ips":
        try:
            api_value = 0 if value_text in ["0", "∞"] else int(value_text)
        except (TypeError, ValueError):
            return "max_unique_ips", None, "❌ Enter a number"
        if not 0 <= api_value <= 100:
            return "max_unique_ips", None, "❌ Value must be between 0 and 100"
        return "max_unique_ips", api_value, None

    if field == "expiry":
        if is_unlimited_expiry_input(value_text):
            return "expiration_rfc3339", None, None
        api_value = parse_date_input(value_text)
        if api_value is None:
            return "expiration_rfc3339", None, "❌ Invalid date"
        return "expiration_rfc3339", api_value, None

    return None, None, "❌ Unknown field"

def format_edit_value(field: str, value) -> str:
    if field == "quota":
        return format_traffic(int(value or 0)) if value else "∞"
    if field == "ips":
        return str(int(value or 0)) if value else "∞"
    return format_datetime(value) if value else "∞"

def format_progress_bar(current: int, total: int, length: int = 10) -> str:
    total = int(total or 0)
    current = int(current or 0)
    if total == 0:
        return "∞"
    pct = min(current / total, 1.0)
    filled = int(pct * length)
    bar = "█" * filled + "░" * (length - filled)
    return f"[{bar}] {pct*100:.0f}%"

def format_datetime(rfc3339: str) -> str:
    try:
        dt = dateparser.isoparse(rfc3339).astimezone(tzlocal())
        if dt.year >= 2090:
            return "∞"
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return (rfc3339 or "")[:16].replace("T", " ")

# ================
# Keyboards
# ================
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
    page_size = BOT_PAGE_SIZE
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

# ================
# FSM
# ================
class CreateUser(StatesGroup):
    name = State()
    secret_type = State()
    custom_secret = State()

class EditUser(StatesGroup):
    waiting_value = State()

# ================
# Inline cancel handlers
# ================
@dp.callback_query(F.data == "create:cancel", StateFilter("*"))
@admin_only
async def cb_cancel_create(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer("Cancelled")
    await state.clear()
    await safe_edit(callback.message, "⚙️ <b>Main menu</b>\nChoose an action:", reply_markup=get_main_menu())

@dp.callback_query(EditUserCB.filter(F.action == "cancel"), StateFilter("*"))
@admin_only
async def cb_cancel_edit(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("Cancelled")
    await state.clear()
    # return to settings
    resp = await telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), MainCB(action="menu"))
    u = resp.get("data") or {}
    await safe_edit(
        callback.message,
        f"⚙️ <b>Settings: {u.get('username', callback_data.username)}</b>\n\nTap a parameter:",
        reply_markup=get_user_settings_keyboard(callback_data.username, u)
    )

# ================
# Handlers - main
# ================
@dp.message(Command("start"))
@admin_only
async def cmd_start(message: types.Message):
    await message.answer("⚙️ <b>Telemt Manager</b>\nChoose an action:", parse_mode="HTML", reply_markup=get_main_menu())

@dp.callback_query(MainCB.filter(F.action == "menu"))
@admin_only
async def nav_menu(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await safe_edit(callback.message, "⚙️ <b>Main menu</b>\nChoose an action:", reply_markup=get_main_menu())

@dp.callback_query(MainCB.filter(F.action == "help"))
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

@dp.message(Command("cancel"))
@admin_only
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Cancelled.", reply_markup=get_main_menu())

@dp.callback_query(MainCB.filter(F.action == "status"))
@admin_only
async def cb_status(callback: types.CallbackQuery):
    await callback.answer("⏳ Loading...")
    health = await telemt_request("GET", "/health")
    stats = await telemt_request("GET", "/stats/summary")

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

# ================
# Handlers - users
# ================
@dp.callback_query(UserCB.filter(F.action == "list"))
@admin_only
async def cb_users_list(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ ...")
    resp = await telemt_request("GET", "/users")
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

@dp.callback_query(UserCB.filter(F.action == "detail"))
@admin_only
async def cb_user_detail(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ ...")
    resp = await telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await safe_answer_error(callback, "User not found", UserCB(action="list", page=callback_data.page))

    text, kb = build_user_detail_view(resp.get("data") or {}, callback_data.page)
    await safe_edit(callback.message, text, reply_markup=kb)

@dp.callback_query(UserCB.filter(F.action.in_(["enable", "disable"])))
@admin_only
async def cb_toggle_user(callback: types.CallbackQuery, callback_data: UserCB):
    action = "enable" if callback_data.action == "enable" else "disable"
    await callback.answer("⏳ ...")
    resp = await set_user_enabled(callback_data.username, callback_data.action == "enable")
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    detail = await telemt_request("GET", f"/users/{callback_data.username}")
    if not detail.get("ok"):
        return await safe_answer_error(callback, detail.get("error"), UserCB(action="list", page=callback_data.page))
    text, kb = build_user_detail_view(detail.get("data") or {}, callback_data.page)
    await callback.answer(f"User {action}d")
    await safe_edit(callback.message, text, reply_markup=kb)

@dp.callback_query(UserCB.filter(F.action == "rotate_confirm"))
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

@dp.callback_query(UserCB.filter(F.action == "rotate_exec"))
@admin_only
async def cb_rotate_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Rotating...")
    resp = await rotate_user_secret(callback_data.username)
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    data = resp.get("data") or {}
    new_secret = data.get("secret", "")
    user = data.get("user") or {}
    if not user:
        detail = await telemt_request("GET", f"/users/{callback_data.username}")
        user = detail.get("data") or {}
    text, kb = build_user_detail_view(user, callback_data.page)
    if new_secret:
        text = f"✅ Secret rotated for <code>{callback_data.username}</code>\n🔑 Secret: <code>{new_secret}</code>\n\n" + text
    await safe_edit(callback.message, text, reply_markup=kb)

@dp.callback_query(UserCB.filter(F.action == "reset_quota_confirm"))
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

@dp.callback_query(UserCB.filter(F.action == "reset_quota_exec"))
@admin_only
async def cb_reset_quota_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Resetting...")
    resp = await reset_user_quota(callback_data.username)
    if not resp.get("ok"):
        return await safe_answer_error(callback, resp.get("error"), UserCB(action="detail", username=callback_data.username, page=callback_data.page))

    detail = await telemt_request("GET", f"/users/{callback_data.username}")
    if not detail.get("ok"):
        return await safe_answer_error(callback, detail.get("error"), UserCB(action="list", page=callback_data.page))
    text, kb = build_user_detail_view(detail.get("data") or {}, callback_data.page)
    text = f"✅ Quota reset for <code>{callback_data.username}</code>\n\n" + text
    await safe_edit(callback.message, text, reply_markup=kb)

@dp.callback_query(UserCB.filter(F.action == "delete_confirm"))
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

@dp.callback_query(UserCB.filter(F.action == "delete_exec"))
@admin_only
async def cb_delete_exec(callback: types.CallbackQuery, callback_data: UserCB):
    await callback.answer("⏳ Deleting...")

    resp = await telemt_request("DELETE", f"/users/{callback_data.username}")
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
# ================
# Handlers - user edit
# ================
@dp.callback_query(EditUserCB.filter(F.action == "settings"))
@admin_only
async def cb_user_settings(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("⏳ ...")
    await state.clear()

    resp = await telemt_request("GET", f"/users/{callback_data.username}")
    if not resp.get("ok"):
        return await callback.answer("❌ User not found", show_alert=True)

    u = resp.get("data") or {}
    await safe_edit(
        callback.message,
        f"⚙️ <b>Settings: {u.get('username', callback_data.username)}</b>\n\nTap a parameter:",
        reply_markup=get_user_settings_keyboard(callback_data.username, u)
    )

@dp.callback_query(EditUserCB.filter(F.action == "edit"))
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

@dp.message(EditUser.waiting_value)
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
    resp = await telemt_request("GET", f"/users/{username}")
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

@dp.callback_query(EditUserCB.filter(F.action == "apply"))
@admin_only
async def cb_apply_edit(callback: types.CallbackQuery, callback_data: EditUserCB, state: FSMContext):
    await callback.answer("⏳ Applying...")

    data = await state.get_data()
    api_field, api_value = data.get("api_field"), data.get("api_value")
    if not api_field:
        await state.clear()
        return await callback.answer("❌ No data", show_alert=True)

    resp = await update_user_field(callback_data.username, api_field, api_value)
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

# ================
# Handlers - create user
# ================
@dp.callback_query(MainCB.filter(F.action == "create"))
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

@dp.message(Command("create"))
@admin_only
async def start_create_command(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📝 <b>Create user</b>\n\nEnter a name (letters, digits, _.-):",
        parse_mode="HTML",
        reply_markup=kb_cancel_to_menu()
    )
    await state.set_state(CreateUser.name)

@dp.message(CreateUser.name)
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

@dp.callback_query(F.data == "secret:auto")
@admin_only
async def create_auto_secret(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    username = data.get("username")
    if not username:
        await state.clear()
        return await safe_edit(callback.message, "Creation session expired.", reply_markup=get_main_menu())
    await perform_create(callback.message, username, secrets.token_hex(16), state)

@dp.callback_query(F.data == "secret:manual")
@admin_only
async def create_manual_secret(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.answer("✏️ Enter secret (32 hex characters):", reply_markup=kb_cancel_to_menu())
    await state.set_state(CreateUser.custom_secret)

@dp.message(CreateUser.custom_secret)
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
    resp = await telemt_request("POST", "/users", {"username": username, "secret": secret})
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

# ================
# Handlers - dc & events
# ================
@dp.callback_query(DcCB.filter(F.action == "list"))
@admin_only
async def cb_dc_list(callback: types.CallbackQuery, callback_data: DcCB):
    global _dc_cache, _dc_cache_time

    await callback.answer("⏳ Loading...")

    now = asyncio.get_running_loop().time()
    if _dc_cache and (now - _dc_cache_time) < DC_CACHE_TTL:
        data = _dc_cache
    else:
        resp = await telemt_request("GET", "/stats/dcs")
        if not resp.get("ok"):
            err = (resp.get("error") or {}).get("message", "Unknown error")
            return await safe_edit(callback.message, f"❌ Error:\n<code>{err}</code>", reply_markup=get_dc_status_keyboard())

        data = resp.get("data") or {}
        _dc_cache = data
        _dc_cache_time = now

    # telemt: data.middle_proxy_enabled/reason/dcs
    middle = bool(data.get("middle_proxy_enabled", False))
    reason = data.get("reason")
    dcs = data.get("dcs") or []

    if not middle:
        text = f"🌍 <b>Data center status</b>\n\nUnavailable: <code>{reason or 'feature_disabled'}</code>"
        return await safe_edit(callback.message, text, reply_markup=get_dc_status_keyboard())

    if not dcs:
        text = "📭 No data"
    else:
        text = "🌍 <b>Data center status</b>\n" + "─" * 30 + "\n"
        dc_names = {1: "US", 2: "EU", 3: "US", 4: "AE", 5: "SG"}

        for row in dcs:
            dc_id = row.get("dc", 0)
            rtt = row.get("rtt_ms")

            if rtt is None:
                status, rtt_str = "🔴", "timeout"
            elif rtt < 100:
                status, rtt_str = "🟢", f"{rtt:.0f}ms"
            elif rtt < 300:
                status, rtt_str = "🟡", f"{rtt:.0f}ms"
            else:
                status, rtt_str = "🔴", f"{rtt:.0f}ms"

            text += f"{status} DC{dc_id} ({dc_names.get(dc_id, '??')}) — {rtt_str}\n"

    await safe_edit(callback.message, text, reply_markup=get_dc_status_keyboard())

@dp.callback_query(EventsCB.filter(F.action.in_(["list", "filter"])))
@admin_only
async def cb_events_list(callback: types.CallbackQuery, callback_data: EventsCB):
    await callback.answer("⏳ Loading...")

    resp = await telemt_request("GET", "/runtime/events/recent?limit=100")
    if not resp.get("ok"):
        err = (resp.get("error") or {}).get("message", "Unknown error")
        return await safe_edit(callback.message, f"❌ Error:\n<code>{err}</code>", reply_markup=get_main_menu())

    data = resp.get("data") or {}
    if not data.get("enabled", True):
        reason = data.get("reason", "feature_disabled")
        return await safe_edit(callback.message, f"📭 Events unavailable: <code>{reason}</code>", reply_markup=get_main_menu())

    payload = data.get("data") or {}
    events = payload.get("events") or []

    filter_type = callback_data.filter_type
    if filter_type == "errors":
        events = [e for e in events if any(x in (e.get("event_type", "").lower()) for x in ["error", "fail", "reject"])]
    elif filter_type == "connections":
        events = [e for e in events if any(x in (e.get("event_type", "").lower()) for x in ["connect", "accepted"])]
    elif filter_type == "rotations":
        events = [e for e in events if "rotate" in (e.get("event_type", "").lower())]

    if not events:
        return await safe_edit(callback.message, "📋 <b>Events</b>\n\n📭 No events", reply_markup=get_events_keyboard(filter_type, 0, 1))

    page_size = EVENTS_PAGE_SIZE
    total = len(events)
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(0, min(callback_data.page, total_pages - 1))

    page_events = events[page * page_size:(page + 1) * page_size]

    text = f"📋 <b>Events</b> (filter: {filter_type})\n\n"
    for event in page_events:
        ts = int(event.get("ts_epoch_secs", 0) or 0)
        hhmm = datetime.fromtimestamp(ts).strftime("%H:%M")
        event_type = event.get("event_type", "unknown")
        context = (event.get("context", "") or "")[:70]

        et = event_type.lower()
        icon = "❌" if any(x in et for x in ["error", "fail", "reject"]) else "✅" if any(x in et for x in ["connect", "accepted"]) else "🔄" if "rotate" in et else "📄"
        text += f"[{hhmm}] {icon} {context}\n"

    text += f"\nPage {page + 1}/{total_pages}"
    await safe_edit(callback.message, text, reply_markup=get_events_keyboard(filter_type, page, total_pages))

# ================
# Catch all
# ================
@dp.callback_query()
async def catch_all_callback(callback: types.CallbackQuery):
    logging.warning(f"Unhandled callback: {callback.data}")
    await callback.answer("⚠️ Unknown command", show_alert=True)

# ================
# Main
# ================
async def main():
    logging.info("🚀 Telemt Bot started (Inline cancel only)")
    logging.info(f"📋 Admin IDs: {ADMIN_IDS}")
    logging.info(f"🌐 API Base: {TELEMT_API_BASE}")

    try:
        await dp.start_polling(bot)
    finally:
        logging.info("🧹 Cleaning up...")
        if _http_session and not _http_session.closed:
            await _http_session.close()
        await bot.session.close()
        logging.info("✅ Shutdown complete")

if __name__ == "__main__":
    asyncio.run(main())
