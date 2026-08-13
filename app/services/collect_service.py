"""Collector service for the MarketDB price sheet (Stage 1)."""

import logging

from app.config import settings
from app.core import now_utc
from app.dtos import MarketdbItemDTO
from app.enums import GAME_APPIDS, Game
from app.repositories.all_items_repository import AllItemsFilteredRepository

logger = logging.getLogger(__name__)


class CollectMarketdbService:
    """Fetch the MarketDB price sheet, pre-filter it, and persist it (USD).

    Only items that pass the Stage 1 pre-filter are written to the database:
        - ``sales >= settings.stage1.min_sales_per_week`` (168h window);
        - ``sales_720h >= settings.stage1.min_sales_month`` (720h window);
        - ``min_price_usd <= median_price <= max_price_usd``.
    """

    def __init__(self, marketdb, items_repo: AllItemsFilteredRepository):
        self.marketdb = marketdb
        self.items_repo = items_repo

    async def run(self, game: Game, run_log_id: int) -> int:
        """
        Fetch MarketDB prices for the weekly (168h) and monthly (720h)
        windows, keep the items that pass the pre-filter, and upsert them
        into ``all_items_filtered``.

        Args:
            game: Game to collect.
            run_log_id: Collector stage run that produced the rows.

        Returns:
            Number of items kept after the pre-filter.
        """
        appid = GAME_APPIDS[game]
        weekly, monthly_sales = await self._fetch(appid)
        items = self._filter(weekly, monthly_sales, game.value, run_log_id)

        affected = await self.items_repo.bulk_upsert(items, now_utc())
        removed = await self.items_repo.delete_except(
            game.value, {i.market_hash_name for i in items}
        )
        logger.info(
            f"MarketDB {game.value}: {len(weekly)} fetched, {len(items)} kept "
            f"(week>={settings.stage1.min_sales_per_week}, month>={settings.stage1.min_sales_month}, "
            f"price {settings.stage1.min_price_usd}-{settings.stage1.max_price_usd} USD; "
            f"{affected} rows upserted, {removed} stale removed)"
        )
        return len(items)

    async def _fetch(self, appid: int) -> tuple[list[dict], dict[str, int]]:
        """Weekly price list + monthly-sales map keyed by item name."""
        weekly = await self.marketdb.get_prices(game=appid)  # 168h, USD
        monthly = await self.marketdb.get_prices(
            game=appid, hours=720, currency="USD"
        )
        monthly_sales = {p["market_hash_name"]: int(p.get("sales", 0)) for p in monthly}
        return weekly, monthly_sales

    def _filter(
        self,
        weekly: list[dict],
        monthly_sales: dict[str, int],
        game: str,
        run_log_id: int,
    ) -> list[MarketdbItemDTO]:
        """Keep items passing sales/price thresholds and map them to DTOs."""
        items: list[MarketdbItemDTO] = []
        for p in weekly:
            median_price = p.get("median_price")
            if median_price is None:
                continue
            median_price = float(median_price)
            market_hash_name = p["market_hash_name"]
            sales = int(p.get("sales", 0))
            sales_720h = monthly_sales.get(market_hash_name, 0)

            if sales < settings.stage1.min_sales_per_week:
                continue
            if sales_720h < settings.stage1.min_sales_month:
                continue
            if not (settings.stage1.min_price_usd <= median_price <= settings.stage1.max_price_usd):
                continue

            items.append(
                MarketdbItemDTO(
                    market_hash_name=market_hash_name,
                    game=game,
                    run_log_id=run_log_id,
                    sales=sales,
                    sales_720h=sales_720h,
                    median_price=median_price,
                    last_price=(
                        float(p["last_price"]) if p.get("last_price") is not None else None
                    ),
                )
            )
        return items
