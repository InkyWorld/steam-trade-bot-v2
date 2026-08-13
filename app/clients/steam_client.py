"""Steam Community Market client - domain methods.

Thin layer over ``SteamHttpClient`` (raw get/post) with a ``RetryPolicy``
(429/connection retries). Each method returns parsed JSON, or ``None`` after
the retry policy gives up.
"""

import json
import logging
import time
from typing import Any
from urllib.parse import quote

from app import constants
from app.clients.rate_limiter import RateLimiter
from app.clients.steam_http import SteamHttpClient
from app.config import settings
from app.utils.retry import RetryPolicy

logger = logging.getLogger(__name__)


class SteamClient:
    """Steam market endpoints used by the bot."""

    def __init__(self, rate_limiter: RateLimiter | None = None):
        self.http = SteamHttpClient(rate_limiter)
        self.retry = RetryPolicy(logger)

    async def get_market_items(self, appid: int) -> list[dict[str, Any]]:
        """Fetch every marketable item for an app via the market search render.

        The response is paginated; each returned entry is a raw search-render
        item whose ``sell_price`` is in the account currency (kopecks for UAH)
        and whose ``asset_description.market_hash_name`` is the market hash
        name.
        """
        items: list[dict[str, Any]] = []
        start = 0
        total = 0
        referer = f"https://steamcommunity.com/market/search?appid={appid}"
        while True:
            batch = await self.retry.call(
                lambda start=start: self.http.get(
                    "/search/render/",
                    params={
                        "query": "",
                        "start": start,
                        "count": 100,
                        "search_descriptions": 0,
                        "sort_column": "popular",
                        "sort_dir": "desc",
                        "appid": appid,
                        "norender": 1,
                    },
                    referer=referer,
                ),
                item_name=f"search:{appid}",
            )
            if not batch:
                break
            results = batch.get("results") or []
            total = batch.get("total_count", 0)
            if not results:
                break
            items.extend(results)
            # Steam caps each page at ~10 rows, so advance by the actual page
            # size instead of the requested ``count``.
            if start + len(results) >= total:
                break
            start += len(results)
        return items

    async def get_order_book(self, appid: int, market_hash_name: str) -> dict[str, Any] | None:
        """Order book (buy/sell tables) for an item."""
        qp = json.dumps([appid, market_hash_name], ensure_ascii=False)
        referer = f"https://steamcommunity.com/market/search?appid={appid}"
        return await self.retry.call(
            lambda: self.http.get(
                "/orderbook",
                params={"q": "Load", "qp": qp},
                referer=referer,
                extra_headers={"x-valve-request-type": "queryAction"},
            ),
            item_name=market_hash_name,
        )

    async def get_my_buy_orders(self) -> list[dict[str, Any]]:
        """Active buy orders from the market."""
        data = await self.retry.call(
            lambda: self.http.get("/mylistings/", params={"norender": 1}),
            item_name="mylistings(buy)",
        )
        if not isinstance(data, dict):
            return []
        return data.get("buy_orders") or []

    async def get_my_sell_listings(self) -> list[dict[str, Any]]:
        """Active sell listings from the market."""
        data = await self.retry.call(
            lambda: self.http.get("/mylistings/", params={"norender": 1}),
            item_name="mylistings(sell)",
        )
        if not isinstance(data, dict):
            return []
        return data.get("listings") or []

    async def get_market_history(self, appid: int) -> dict[str, Any]:
        """User's market transaction history for a game."""
        return await self.retry.call(
            lambda: self.http.get(
                "/myhistory/render/",
                params={"start": 0, "count": 100, "norender": 1, "appid": appid},
            ),
            item_name=f"history:{appid}",
        )

    async def get_price_history(
        self,
        appid: int,
        market_hash_name: str,
        days: int | None = None,
    ) -> list[dict[str, Any]]:
        """Price history for an item (list of ``{date, price, volume}``).

        When ``days`` is given, only the last ``days`` of history are fetched
        (Steam's ``start_date``/``end_date`` window), keeping the request and
        payload small.

        Requires the ``steamLoginSecure`` cookie; without it Steam returns 400.
        """
        if not settings.steam.login_secure:
            raise RuntimeError("steam_login_secure is not set; cannot fetch price history")
        params = {"appid": appid, "market_hash_name": market_hash_name}
        if days is not None and days > 0:
            now = int(time.time())
            params["start_date"] = now - days * 86400
            params["end_date"] = now + 86400
        encoded = quote(market_hash_name, safe="")
        referer = f"https://steamcommunity.com/market/listings/{appid}/{encoded}"
        data = await self.retry.call(
            lambda: self.http.get("/pricehistory/", params=params, referer=referer),
            item_name=market_hash_name,
        )
        if data is None:
            return []
        prices = data.get("prices")
        if not isinstance(prices, list):
            return []
        return [
            {"date": entry[0], "price": float(entry[1]), "volume": int(entry[2])} for entry in prices
        ]

    async def cancel_buy_order(self, buy_orderid: str) -> dict[str, Any]:
        """Cancel an active buy order."""
        if not settings.steam.sessionid:
            raise RuntimeError("steam_sessionid is not set; cannot cancel buy orders")
        return await self.retry.call(
            lambda: self.http.post(
                "/cancelbuyorder/",
                fields={"sessionid": settings.steam.sessionid or "", "buy_orderid": buy_orderid},
            ),
            item_name=f"order:{buy_orderid}",
        )

    async def place_buy_order(
        self,
        appid: int,
        market_hash_name: str,
        price_total_minor: int,
        currency: int = constants.STEAM_CURRENCY_UAH,
        quantity: int = 1,
    ) -> dict[str, Any]:
        """Place a buy order on the Steam market.

        ``price_total_minor`` is the total in minor units of the account
        currency (kopecks for UAH). The ``sessionid`` cookie is required (CSRF).
        """
        if not settings.steam.sessionid:
            raise RuntimeError("steam_sessionid is not set; cannot place buy orders")
        encoded = quote(market_hash_name, safe="")
        referer = f"https://steamcommunity.com/market/listings/{appid}/{encoded}?buy=1"
        # Steam expects a multipart/form-data body with the full field set
        # (including billing/address fields) for a valid buy order.
        fields = {
            "sessionid": settings.steam.sessionid or "",
            "currency": str(currency),
            "appid": str(appid),
            "market_hash_name": market_hash_name,
            "price_total": str(price_total_minor),
            "tradefee_tax": "0",
            "quantity": str(quantity),
            "first_name": "",
            "last_name": "",
            "billing_address": "",
            "billing_address_two": "",
            "billing_country": "UA",
            "billing_city": "",
            "billing_state": "",
            "billing_postal_code": "",
            "confirmation": "0",
            "save_my_address": "1",
        }
        return await self.retry.call(
            lambda: self.http.post("/createbuyorder/", fields=fields, referer=referer),
            item_name=market_hash_name,
        )

    async def place_sell_order(
        self,
        appid: int,
        contextid: str,
        assetid: str,
        price_minor: int,
        amount: int = 1,
    ) -> dict[str, Any]:
        """List an owned item for sale (``price_minor`` in account-currency minor units)."""
        if not settings.steam.sessionid:
            raise RuntimeError("steam_sessionid is not set; cannot place sell orders")
        fields = {
            "sessionid": settings.steam.sessionid or "",
            "appid": str(appid),
            "contextid": contextid,
            "assetid": assetid,
            "amount": str(amount),
            "price": str(price_minor),
        }
        return await self.retry.call(
            lambda: self.http.post("/sellitem/", fields=fields),
            item_name=assetid,
        )

    async def cancel_sell_order(self, listingid: str) -> dict[str, Any]:
        """Remove an active sell listing from the market."""
        if not settings.steam.sessionid:
            raise RuntimeError("steam_sessionid is not set; cannot cancel sell orders")
        return await self.retry.call(
            lambda: self.http.post(
                f"/removelisting/{listingid}/",
                fields={"sessionid": settings.steam.sessionid or ""},
            ),
            item_name=listingid,
        )
