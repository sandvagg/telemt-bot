import logging
import os

from dotenv import load_dotenv

load_dotenv()

TELEMT_API_BASE = os.getenv("TELEMT_API_BASE", "http://127.0.0.1:9091")
AUTH_HEADER = os.getenv("TELEMT_API_AUTH_HEADER") or os.getenv("TELEMT_AUTH_HEADER", "")
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS_RAW = os.getenv("BOT_ADMIN_IDS", "")
DC_CACHE_TTL = int(os.getenv("DC_CACHE_TTL", "60"))
TELEMT_WEB_HOST = os.getenv("TELEMT_WEB_HOST", "").strip().rstrip("/")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
BOT_PAGE_SIZE = max(1, int(os.getenv("BOT_PAGE_SIZE", "8")))
EVENTS_PAGE_SIZE = max(1, int(os.getenv("EVENTS_PAGE_SIZE", "10")))
PROXY_URL = os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY")

if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN is not set")

ADMIN_IDS = {int(x.strip()) for x in ADMIN_IDS_RAW.split(",") if x.strip()}
if not ADMIN_IDS:
    raise ValueError("❌ BOT_ADMIN_IDS is not set")

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler()]
)
