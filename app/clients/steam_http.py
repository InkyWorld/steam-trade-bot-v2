"""Low-level Steam Community Market HTTP client.

Steam rejects plain ``httpx`` TLS fingerprints, so requests use ``curl_cffi``
with a Chrome impersonation. The ``steamLoginSecure`` cookie is added when
configured (required for ``pricehistory``). ``get``/``post`` pace calls via a
``RateLimiter`` and raise on HTTP errors (so a ``RetryPolicy`` upstream can
retry).
"""

import logging
from typing import Any
from urllib.parse import unquote

from curl_cffi.curl import CurlMime
from curl_cffi.requests import AsyncSession

from app.clients.rate_limiter import RateLimiter
from app.config import settings

logger = logging.getLogger(__name__)

BASE_URL = "https://steamcommunity.com/market"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}



def _cookie() -> str | None:
    s = settings.steam
    # .env usually stores steamLoginSecure URL-encoded (%7C%7C = ||); the
    # Cookie header needs the decoded value.
    login_secure = unquote(s.login_secure) if s.login_secure else None
    cookies = [
        ("steamLoginSecure", login_secure),
        ("sessionid", s.sessionid),
        ("browserid", s.browserid),
        ("steamCountry", s.country),
        ("timezoneOffset", s.timezone_offset),
        ("Steam_Language", s.language),
        ("webTradeEligibility", s.web_trade_eligibility),
        ("timezoneName", s.timezone_name),
    ]
    return "; ".join(f"{k}={v}" for k, v in cookies if v) or None


class SteamHttpClient:
    """Raw get/post over the Steam market (rate-paced, JSON)."""

    def __init__(self, rate_limiter: RateLimiter | None = None):
        self.rate_limiter = rate_limiter
        self._cookie = _cookie()

    # ---- headers ----
    def _base_headers(self) -> dict[str, str]:
        return dict(BROWSER_HEADERS)

    def market_headers(self, referer: str) -> dict[str, str]:
        """Headers for a plain page/AJAX market request."""
        headers = self._base_headers()
        headers["Referer"] = referer
        if self._cookie:
            headers["Cookie"] = self._cookie
        return headers

    def ajax_headers(self, referer: str) -> dict[str, str]:
        """Headers for Steam's XMLHttpRequest POST endpoints."""
        headers = self.market_headers(referer)
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Origin"] = "https://steamcommunity.com"
        headers["Accept"] = "application/json, text/javascript, */*; q=0.01"
        return headers

    # ---- requests ----
    async def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        referer: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """GET a market endpoint and return parsed JSON.

        Raises on non-2xx (the message includes the HTTP status so a retry
        policy can detect 429).
        """
        if self.rate_limiter is not None:
            await self.rate_limiter.acquire()

        headers = self.market_headers(referer or "https://steamcommunity.com/market/")
        if extra_headers:
            headers.update(extra_headers)
        async with AsyncSession(impersonate="chrome120") as session:
            resp = await session.get(f"{BASE_URL}{path}", params=params, headers=headers, timeout=30)
            return self._json_or_raise(resp, path)

    async def post(
        self,
        path: str,
        *,
        fields: dict[str, str],
        referer: str | None = None,
    ) -> dict[str, Any]:
        """POST multipart fields to a market endpoint and return parsed JSON.

        Raises on non-2xx (with the HTTP status in the message). Returns the
        parsed body even on some error statuses (e.g. 406 + need_confirmation).
        """
        if self.rate_limiter is not None:
            await self.rate_limiter.acquire()

        headers = self.ajax_headers(referer or "https://steamcommunity.com/market/")
        async with AsyncSession(impersonate="chrome120") as session:
            resp = await session.post(
                f"{BASE_URL}{path}",
                multipart=CurlMime(),
                data=fields,
                headers=headers,
                timeout=30,
            )
            body = self._safe_json(resp)
            if resp.status_code != 200:
                # A 406 + need_confirmation means the order was accepted but
                # must be confirmed via Steam Guard.
                if body.get("need_confirmation"):
                    return body
                raise RuntimeError(f"POST {path} HTTP {resp.status_code}: {resp.text[:400]}")
            return body

    def _safe_json(self, resp) -> dict[str, Any]:
        try:
            return resp.json()
        except ValueError:
            return {}

    def _json_or_raise(self, resp, path: str) -> dict[str, Any]:
        # Steam returns 500 {"success":false,"prices":false} when the item
        # has no price history at all - that is "no data", not an error.
        if resp.status_code == 500 and path == "/pricehistory/":
            body = self._safe_json(resp)
            if body.get("prices") is False:
                return body
        if resp.status_code != 200:
            logger.error(f"GET {path} HTTP {resp.status_code}: {resp.text[:300]}")
            resp.raise_for_status()
        try:
            return resp.json()
        except ValueError as e:
            raise RuntimeError(f"GET {path}: invalid JSON ({e})") from e
