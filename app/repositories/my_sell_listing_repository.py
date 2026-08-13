"""Repository for my_sell_listings (the ownership mirror)."""

from datetime import datetime

from sqlalchemy import func, select

from app.models import MySellListing


class MySellListingRepository:
    def __init__(self, session):
        self._session = session

    def add_new(
        self,
        *,
        game: str,
        name: str,
        bought_at: datetime,
        buy_price_usd: float,
        status: str,
        listed_at: datetime,
        banned_to: datetime,
        asset_id: str,
        context_id: str,
        sell_price_usd: float | None,
        estimated_profit_pct: float | None,
    ) -> MySellListing:
        """Create a new ownership row (not flushed yet)."""
        row = MySellListing(
            game=game,
            market_hash_name=name,
            bought_at=bought_at,
            buy_price_usd=buy_price_usd,
            status=status,
            listed_at=listed_at,
            banned_to=banned_to,
            asset_id=asset_id,
            context_id=context_id,
            sell_price_usd=sell_price_usd,
            estimated_profit_pct=estimated_profit_pct,
        )
        self._session.add(row)
        return row

    async def owned_counts(self, game: str) -> dict[str, int]:
        """Owned copies per item (all rows are live ownership - SOLD rows are
        deleted, so no status filter is needed)."""
        rows = (
            await self._session.execute(
                select(
                    MySellListing.market_hash_name,
                    func.count(MySellListing.id),
                )
                .where(MySellListing.game == game)
                .group_by(MySellListing.market_hash_name)
            )
        ).all()
        return {name: cnt for name, cnt in rows}

    async def seen_pairs(self, game: str) -> set[tuple[str, str]]:
        """Existing ``(name, asset_id)`` pairs (dedupe for purchase matching)."""
        rows = (
            await self._session.execute(
                select(MySellListing.market_hash_name, MySellListing.asset_id).where(MySellListing.game == game)
            )
        ).all()
        return {(name, asset_id) for name, asset_id in rows}

    async def get_managed(self, game: str, statuses: list[str], before: datetime | None = None) -> list[MySellListing]:
        """Listings in the given statuses, optionally only those past ``before``."""
        stmt = select(MySellListing).where(
            MySellListing.game == game,
            MySellListing.status.in_(statuses),
        )
        if before is not None:
            stmt = stmt.where(MySellListing.banned_to <= before)
        return list((await self._session.execute(stmt)).scalars())

    async def get_active_sorted(self, game: str, statuses: list[str]) -> list[MySellListing]:
        """Active listings (FIFO by bought_at) - used for SOLD matching."""
        stmt = (
            select(MySellListing)
            .where(MySellListing.game == game, MySellListing.status.in_(statuses))
            .order_by(MySellListing.bought_at)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def delete(self, row: MySellListing) -> None:
        """Drop a mirror row (the item was sold - the deal lives in deal_history)."""
        await self._session.delete(row)
