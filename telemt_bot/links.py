import re
from typing import Optional
from urllib.parse import parse_qs, urlparse

from . import config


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
    if not config.TELEMT_WEB_HOST:
        return None
    raw_secret = extract_user_secret(user_data)
    if not raw_secret:
        return None
    return f"tg://webproxy?server={config.TELEMT_WEB_HOST}&secret=dd{raw_secret}"
