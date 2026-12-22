import re
from datetime import datetime, timedelta
from typing import Optional

from dateutil import parser as dateparser
from dateutil.tz import tzlocal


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
