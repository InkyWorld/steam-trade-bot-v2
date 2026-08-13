"""Repository for buy_order_log."""

from sqlalchemy import select, update

from app.models import BuyOrderLog


class BuyOrderLogRepository:
    def __init__(self, session):
        self._session = session

    def add(
        self,
        *,
        game: str,
        name: str,
        steam_buy_order_id: str | None,
        bid_price_usd: float,
        buy_meta: dict | None,
    ) -> BuyOrderLog:
        """Append a placement record (immutable log)."""
        row = BuyOrderLog(
            game=game,
            market_hash_name=name,
            steam_buy_order_id=steam_buy_order_id,
            bid_price_usd=bid_price_usd,
            buy_meta=buy_meta,
        )
        self._session.add(row)
        return row

    async def latest_meta_by_name(
        self, game: str, name: str, *, only_open: bool = False
    ) -> dict | None:
        """The most recent un-filled buy meta for an item, or ``None``.

        Args:
            game, name: Identify the item.
            only_open: When True, ignore records that already filled.
        """
        stmt = (
            select(BuyOrderLog)
            .where(
                BuyOrderLog.game == game,
                BuyOrderLog.market_hash_name == name,
            )
            .order_by(BuyOrderLog.id.desc())
            .limit(20)
        )
        rows = list((await self._session.execute(stmt)).scalars())
        for r in rows:
            if only_open and r.filled_at is not None:
                continue
            if r.buy_meta:
                return r.buy_meta
        return None

    async def mark_filled(
        self, game: str, name: str, steam_buy_order_id: str | None, filled_at
    ) -> int:
        """Mark the matching open placement as filled."""
        stmt = (
            update(BuyOrderLog)
            .where(
                BuyOrderLog.game == game,
                BuyOrderLog.market_hash_name == name,
                BuyOrderLog.steam_buy_order_id == steam_buy_order_id,
                BuyOrderLog.filled_at.is_(None),
            )
            .values(filled_at=filled_at)
        )
        result = await self._session.execute(stmt)
        return result.rowcount
