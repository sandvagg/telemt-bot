import asyncio
import importlib.util
import os
from datetime import datetime, timedelta
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

ROOT = Path(__file__).resolve().parents[1]

os.environ.setdefault("BOT_TOKEN", "123456:TEST")
os.environ.setdefault("BOT_ADMIN_IDS", "1")
os.environ.setdefault("TELEMT_API_BASE", "http://127.0.0.1:1")
os.environ.setdefault("TELEMT_API_AUTH_HEADER", "test-token")
os.environ.setdefault("TELEMT_WEB_HOST", "proxy.example")


def load_bot():
    spec = importlib.util.spec_from_file_location("telemt_bot", ROOT / "telemt-bot.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


bot = load_bot()


def test_format_traffic():
    assert bot.format_traffic(0) == "0 B"
    assert bot.format_traffic(5_000_000) == "5.0 MB"
    assert bot.format_traffic(1_000_000_000) == "1.00 GB"


def test_parse_quota_input():
    assert bot.parse_quota_input("10GB") == 10_000_000_000
    assert bot.parse_quota_input("500 MB") == 500_000_000
    assert bot.parse_quota_input("1.5TB") == 1_500_000_000_000
    assert bot.parse_quota_input("0") == 0
    assert bot.parse_quota_input("∞") == 0
    assert bot.parse_quota_input("nope") is None


def test_parse_date_input():
    assert bot.is_unlimited_expiry_input("∞")
    assert bot.is_unlimited_expiry_input("never")
    assert bot.parse_date_input("∞") is None

    now = datetime.now()
    relative = bot.parse_date_input("+7d")
    assert relative is not None
    assert datetime.fromisoformat(relative).timestamp() > now.timestamp()

    finite_input = (now + timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
    finite = bot.parse_date_input(finite_input)
    assert finite is not None
    assert datetime.fromisoformat(finite).timestamp() > now.timestamp()

    assert bot.parse_date_input("not a date") is None


def test_format_progress_bar_and_datetime():
    assert "50%" in bot.format_progress_bar(50, 100)
    assert bot.format_progress_bar(50, 0) == "∞"
    assert bot.format_datetime("2099-12-31T23:59:00Z") == "∞"


def test_expiry_unlimited_payload_and_preview(monkeypatch):
    api_field, api_value, error = bot.parse_edit_value("expiry", "∞")
    assert (api_field, api_value, error) == ("expiration_rfc3339", None, None)
    assert bot.format_edit_value("expiry", api_value) == "∞"
    assert bot.format_edit_value("expiry", "2035-01-01T12:00:00+03:00") != "∞"

    finite_field, finite_value, finite_error = bot.parse_edit_value("expiry", "+7d")
    assert finite_field == "expiration_rfc3339"
    assert finite_value is not None
    assert finite_error is None

    invalid_field, invalid_value, invalid_error = bot.parse_edit_value("expiry", "not a date")
    assert invalid_field == "expiration_rfc3339"
    assert invalid_value is None
    assert invalid_error is not None

    called = {}

    async def fake_request(method, path, json_data=None):
        called["method"] = method
        called["path"] = path
        called["json_data"] = json_data
        return {"ok": True, "data": {}}

    monkeypatch.setattr(bot, "telemt_request", fake_request)
    result = asyncio.run(bot.update_user_field("alice", api_field, api_value))
    assert result["ok"] is True
    assert called == {
        "method": "PATCH",
        "path": "/users/alice",
        "json_data": {"expiration_rfc3339": None},
    }


def test_set_user_enabled_helper(monkeypatch):
    calls = []
    responses = iter([
        {"ok": True, "data": {"enabled": True}},
        {"ok": False, "error": {"code": "api_error", "message": "denied"}},
    ])

    async def fake_request(method, path, json_data=None):
        calls.append((method, path, json_data))
        return next(responses)

    monkeypatch.setattr(bot, "telemt_request", fake_request)

    async def scenario():
        success = await bot.set_user_enabled("alice", True)
        error = await bot.set_user_enabled("alice", False)
        assert success["ok"] is True
        assert error["ok"] is False

    asyncio.run(scenario())
    assert calls == [
        ("POST", "/users/alice/enable", None),
        ("POST", "/users/alice/disable", None),
    ]


def test_rotate_user_secret_helper(monkeypatch):
    calls = []
    responses = iter([
        {"ok": True, "data": {"secret": "abc", "user": {}}},
        {"ok": False, "error": {"code": "api_error", "message": "denied"}},
    ])

    async def fake_request(method, path, json_data=None):
        calls.append((method, path, json_data))
        return next(responses)

    monkeypatch.setattr(bot, "telemt_request", fake_request)

    async def scenario():
        success = await bot.rotate_user_secret("alice")
        error = await bot.rotate_user_secret("alice")
        assert success["ok"] is True
        assert error["ok"] is False

    asyncio.run(scenario())
    assert calls == [
        ("POST", "/users/alice/rotate-secret", None),
        ("POST", "/users/alice/rotate-secret", None),
    ]


def test_reset_user_quota_helper(monkeypatch):
    calls = []
    responses = iter([
        {"ok": True, "data": {}},
        {"ok": False, "error": {"code": "api_error", "message": "denied"}},
    ])

    async def fake_request(method, path, json_data=None):
        calls.append((method, path, json_data))
        return next(responses)

    monkeypatch.setattr(bot, "telemt_request", fake_request)

    async def scenario():
        success = await bot.reset_user_quota("alice")
        error = await bot.reset_user_quota("alice")
        assert success["ok"] is True
        assert error["ok"] is False

    asyncio.run(scenario())
    assert calls == [
        ("POST", "/users/alice/reset-quota", None),
        ("POST", "/users/alice/reset-quota", None),
    ]


def test_extract_secret_and_web_link():
    raw = "00112233445566778899aabbccddeeff"
    tls_link = f"tg://proxy?server=example.com&port=4443&secret=ee{raw}{'6578616d706c652e636f6d'}"
    user = {"links": {"classic": [], "secure": [], "tls": [tls_link]}}
    assert bot.extract_user_secret(user) == raw
    assert bot.build_web_link(user) == f"tg://webproxy?server=proxy.example&secret=dd{raw}"

    secure_link = f"tg://proxy?server=example.com&port=443&secret=dd{raw}"
    assert bot.extract_user_secret({"links": {"secure": [secure_link]}}) == raw
    classic_link = f"tg://proxy?server=example.com&port=443&secret={raw}"
    assert bot.extract_user_secret({"links": {"classic": [classic_link]}}) == raw


def test_web_link_hidden_without_server(monkeypatch):
    monkeypatch.setattr(bot, "TELEMT_WEB_HOST", "")
    user = {"links": {"classic": ["tg://proxy?server=x&port=443&secret=" + "a" * 32]}}
    assert bot.build_web_link(user) is None


def test_user_detail_view_buttons(monkeypatch):
    monkeypatch.setattr(bot, "TELEMT_WEB_HOST", "proxy.example")
    raw = "00112233445566778899aabbccddeeff"
    tls_link = f"tg://proxy?server=example.com&port=4443&secret=ee{raw}{'6578616d706c652e636f6d'}"
    user = {
        "username": "alice",
        "enabled": True,
        "current_connections": 0,
        "active_unique_ips": 0,
        "max_unique_ips": 0,
        "total_octets": 0,
        "data_quota_bytes": 0,
        "links": {"tls": [tls_link]},
    }
    text, keyboard = bot.build_user_detail_view(user, 0)
    callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row if b.callback_data]
    assert "Enabled" in text
    assert any("disable" in cb for cb in callbacks)
    assert any("rotate_confirm" in cb for cb in callbacks)
    assert any("reset_quota_confirm" in cb for cb in callbacks)
    copy_buttons = [b for row in keyboard.inline_keyboard for b in row if b.copy_text]
    assert any(b.copy_text.text.startswith("tg://webproxy?") for b in copy_buttons)

    user["enabled"] = False
    _, keyboard = bot.build_user_detail_view(user, 0)
    callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row if b.callback_data]
    assert any("enable" in cb for cb in callbacks)


def test_telemt_request_normalizes_path_and_auth():
    async def scenario():
        seen = {}

        async def health(request):
            seen["path"] = request.path
            seen["auth"] = request.headers.get("Authorization")
            return web.json_response({"ok": True, "data": {"status": "ok"}})

        async def rotate(request):
            seen["method"] = request.method
            seen["path"] = request.path
            return web.json_response({"ok": True, "data": {"secret": "x", "user": {}}})

        app = web.Application()
        app.router.add_get("/v1/health", health)
        app.router.add_post("/v1/users/alice/rotate-secret", rotate)
        server = TestServer(app)
        await server.start_server()
        try:
            bot.TELEMT_API_BASE = str(server.make_url("")).rstrip("/") + "/v1"
            bot.AUTH_HEADER = "test-token"
            bot._http_session = None
            bot._session_lock = asyncio.Lock()

            result = await bot.telemt_request("GET", "/health")
            assert result["ok"] is True
            assert seen == {"path": "/v1/health", "auth": "test-token"}

            result = await bot.telemt_request("POST", "/users/alice/rotate-secret")
            assert result["ok"] is True
            assert seen == {"method": "POST", "path": "/v1/users/alice/rotate-secret", "auth": "test-token"}
        finally:
            if bot._http_session is not None and not bot._http_session.closed:
                await bot._http_session.close()
            bot._http_session = None
            await server.close()

    asyncio.run(scenario())
