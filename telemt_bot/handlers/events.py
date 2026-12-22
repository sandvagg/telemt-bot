from datetime import datetime

from aiogram import F, Router, types

from .. import api, config
from ..keyboards import EventsCB, get_events_keyboard, get_main_menu
from ..ui import safe_edit
from ..utils import admin_only

router = Router()


@router.callback_query(EventsCB.filter(F.action.in_(["list", "filter"])))
@admin_only
async def cb_events_list(callback: types.CallbackQuery, callback_data: EventsCB):
    await callback.answer("⏳ Loading...")

    resp = await api.telemt_request("GET", "/runtime/events/recent?limit=100")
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

    page_size = config.EVENTS_PAGE_SIZE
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
