import asyncio
from typing import Optional

from aiogram import F, Router, types

from .. import api, config
from ..keyboards import DcCB, get_dc_status_keyboard
from ..ui import safe_edit
from ..utils import admin_only

router = Router()

_dc_cache: Optional[dict] = None
_dc_cache_time: float = 0.0


@router.callback_query(DcCB.filter(F.action == "list"))
@admin_only
async def cb_dc_list(callback: types.CallbackQuery, callback_data: DcCB):
    global _dc_cache, _dc_cache_time

    await callback.answer("⏳ Loading...")

    now = asyncio.get_running_loop().time()
    if _dc_cache and (now - _dc_cache_time) < config.DC_CACHE_TTL:
        data = _dc_cache
    else:
        resp = await api.telemt_request("GET", "/stats/dcs")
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
