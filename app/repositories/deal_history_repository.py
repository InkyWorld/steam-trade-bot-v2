"""Repository for deal_history (the completed-deals ledger)."""

from datetime import datetime

from sqlalchemy import select

from app.models import DealHistory


class DealHistoryRepository:
    def __init__(self, session):
        self._session = session

    def add_new(
        self,
        *,
        game: str,
        name: str,
        asset_id: str,
        bought_at: datetime,
        buy_price_usd: float,
        realistic_sell_price_usd_at_buy_moment: float | None,
        estimated_profit_pct: float | None,
        buy_meta: dict | None,
    ) -> DealHistory:
        """Create a deal buy-half row (not flushed yet)."""
        row = DealHistory(
            game=game,
            market_hash_name=name,
            asset_id=asset_id,
            bought_at=bought_at,
            buy_price_usd=buy_price_usd,
            realistic_sell_price_usd_at_buy_moment=realistic_sell_price_usd_at_buy_moment,
            estimated_profit_pct=estimated_profit_pct,
            buy_meta=buy_meta,
        )
        self._session.add(row)
        return row

    async def open_by_game(self, game: str) -> list[DealHistory]:
        """Deals with a buy half but not yet sold."""
        return list(
            (
                await self._session.execute(
                    select(DealHistory).where(
                        DealHistory.game == game,
                        DealHistory.sold_at.is_(None),
                    )
                )
            ).scalars()
        )

    async def exists_by_asset(self, asset_id: str) -> bool:
        """True when this exact asset id is already recorded in deal_history."""
        result = await self._session.execute(
            select(DealHistory.id).where(DealHistory.asset_id == asset_id).limit(1)
        )
        return result.first() is not None
