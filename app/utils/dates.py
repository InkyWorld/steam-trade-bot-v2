"""Date parsing helpers for Steam market data."""

from datetime import date, datetime


def parse_steam_date(date_str: str) -> date | None:
    """Parse a Steam history date (e.g. ``"Nov 27 2013 01: +0"``)."""
    try:
        return datetime.strptime(date_str.replace("+0", "+0000"), "%b %d %Y %H: %z").date()
    except (ValueError, TypeError):
        return None
