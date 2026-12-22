# Telemt Bot

Telegram bot for managing Telemt proxies through the Telemt Control API.

## Features

- Server status and uptime summary
- User management: list, details, create, delete
- User actions: enable/disable, rotate secret, reset quota
- Per-user settings: traffic quota, IP limit, expiry (`∞` clears the expiry)
- Connection links: TLS and optional WEB link (`tg://webproxy`) when `TELEMT_WEB_HOST` is set
- Data center status and recent runtime events

## Configuration

All settings are passed as environment variables (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `BOT_TOKEN` | required | Telegram bot token from @BotFather |
| `BOT_ADMIN_IDS` | required | Comma-separated Telegram user IDs allowed to use the bot |
| `TELEMT_API_BASE` | `http://127.0.0.1:9091` | Telemt API base URL (with or without `/v1`) |
| `TELEMT_API_AUTH_HEADER` | empty | `Authorization` header value for Telemt API |
| `TELEMT_WEB_HOST` | empty | Public hostname for `tg://webproxy` links; empty hides the WEB link button |
| `LOG_LEVEL` | `INFO` | Logging level |
| `BOT_PAGE_SIZE` | `8` | Users per page |
| `DC_CACHE_TTL` | `60` | Data center status cache TTL in seconds |
| `EVENTS_PAGE_SIZE` | `10` | Events per page |
| `HTTPS_PROXY` / `HTTP_PROXY` | empty | Optional egress proxy |

## Local Run

```bash
cp .env.example .env
# Fill .env with your data
docker compose up -d --build
```

## Development

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m py_compile telemt-bot.py telemt_bot/*.py telemt_bot/handlers/*.py
python3 -m ruff check .
python3 -m pytest -q
```

## Layout

- `telemt-bot.py` — entrypoint
- `telemt_bot/` — bot package: configuration, API client, formatting, links, keyboards, views, and handlers
- `tests/` — pytest suite

## Docker Image

Images for `linux/amd64` and `linux/arm64` are built and pushed to
`ghcr.io/sandvagg/telemt-bot` by the `Build & push docker image` workflow on
version tags (`v*.*.*`). Use pinned release tags (for example
`ghcr.io/sandvagg/telemt-bot:1.0.3`) instead of `latest`.
