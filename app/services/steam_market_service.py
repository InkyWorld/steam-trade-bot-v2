"""Collector service for the Steam market search (Stage 1 source).

Used for games that have no MarketDB price sheet (DST, Payday 2, PUBG).
The Steam market search returns ``sell_price`` in the account currency
(kopecks for UAH); prices are converted to USD with the cached exchange
rate and filtered to ``settings.stage1.min_price_usd..max_price_usd``. Steam does
not expose weekly/monthly sales counts here, so the sales fields are 0.
"""

import logging

from app.config import settings
from app.core import now_utc
from app.dtos import MarketdbItemDTO
from app.enums import GAME_APPIDS, Game
from app.repositories.all_items_repository import AllItemsFilteredRepository

logger = logging.getLogger(__name__)


class CollectSteamMarketService:
    """Fetch and pre-filter a game's marketable items from the Steam market."""

    def __init__(
        self,
        steam_client,
        items_repo: AllItemsFilteredRepository,
        usd_to_uah_rate: float,
    ):
        self.steam_client = steam_client
        self.items_repo = items_repo
        self.rate = usd_to_uah_rate

    async def run(self, game: Game, run_log_id: int) -> int:
        """
        Fetch every marketable item from the Steam market search, keep the
        ones whose USD price is within ``settings.stage1.min_price_usd..max_price_usd``,
        and upsert them into ``all_items_filtered`` (removing stale rows).

        Args:
            game: Game to collect.
            run_log_id: Collector stage run that produced the rows.

        Returns:
            Number of items kept after the price filter.
        """
        appid = GAME_APPIDS[game]
        raw_items = await self.steam_client.get_market_items(appid)

        rows: list[MarketdbItemDTO] = []
        seen: set[str] = set()
        for entry in raw_items:
            sell_price = entry.get("sell_price")
            ad = entry.get("asset_description") or {}
            market_hash_name = ad.get("market_hash_name")
            if sell_price is None or not market_hash_name or market_hash_name in seen:
                continue
            # sell_price is in the account currency's subunit (kopecks for UAH).
            usd = (sell_price / 100.0) / self.rate
            if not (settings.stage1.min_price_usd <= usd <= settings.stage1.max_price_usd):
                continue
            seen.add(market_hash_name)
            rows.append(
                MarketdbItemDTO(
                    market_hash_name=market_hash_name,
                    game=game.value,
                    run_log_id=run_log_id,
                    sales=0,
                    sales_720h=0,
                    median_price=usd,
                    last_price=usd,
                )
            )

        affected = await self.items_repo.bulk_upsert(rows, now_utc())
        removed = await self.items_repo.delete_except(
            game.value, {r.market_hash_name for r in rows}
        )
        logger.info(
            f"Steam market {game.value}: {len(raw_items)} fetched, {len(rows)} kept "
            f"(price {settings.stage1.min_price_usd}-{settings.stage1.max_price_usd} USD; "
            f"{affected} rows upserted, {removed} stale removed)"
        )
        return len(rows)
