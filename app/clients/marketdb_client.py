"""Async client for the MarketDB public API (long-lived httpx client)."""

import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class MarketdbClient:
    """Async client for MarketDB endpoints (one shared httpx session)."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def _session(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=60)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def get_prices(
        self, game: int, hours: int = 168, currency: str = "USD"
    ) -> list[dict[str, Any]]:
        """Fetch the price sheet for a game.

        Args:
            game: Steam App ID of the game.
            hours: Window (24/168/720).
            currency: Output currency (all prices converted).

        Returns:
            List of ``{market_hash_name, sales, avg_price, median_price,
            min_price, max_price, volume, last_price}`` dicts.
        """
        client = await self._session()
        params = {"game": game, "hours": hours, "currency": currency}
        resp = await client.get(f"{settings.marketdb.base_url}/prices", params=params)
        resp.raise_for_status()
        return resp.json().get("items", [])

    async def get_exchange_rate(self, code: str = "UAH") -> float | None:
        """Fetch the internal Steam exchange rate (USD base).

        Args:
            code: ISO currency code (e.g. ``UAH``).

        Returns:
            Units of ``code`` per 1 USD, or ``None``.
        """
        client = await self._session()
        resp = await client.get(f"{settings.marketdb.base_url}/exchange-rates")
        resp.raise_for_status()
        for rate in resp.json().get("rates", []):
            if rate.get("code") == code:
                return float(rate["rate"])
        return None
