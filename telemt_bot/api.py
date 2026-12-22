import asyncio
from typing import Optional, Union

import aiohttp

from . import config

_http_session: Optional[aiohttp.ClientSession] = None
_session_lock = asyncio.Lock()


async def get_http_session() -> aiohttp.ClientSession:
    global _http_session
    async with _session_lock:
        if _http_session is None or _http_session.closed:
            _http_session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    return _http_session


async def close_http_session() -> None:
    global _http_session
    if _http_session and not _http_session.closed:
        await _http_session.close()


async def telemt_request(method: str, path: str, json_data: Optional[dict] = None) -> dict:
    base = config.TELEMT_API_BASE.rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]

    if not path.startswith("/"):
        path = "/" + path
    if not path.startswith("/v1/"):
        path = "/v1" + path

    url = f"{base}{path}"
    headers = {"Content-Type": "application/json"}
    if config.AUTH_HEADER:
        headers["Authorization"] = config.AUTH_HEADER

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
