"""Repository for price_history."""

from datetime import date, datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from app import constants
from app.models import PriceHistory


class PriceHistoryRepository:
    def __init__(self, session):
        self._session = session

    async def last_days(
        self, game: str, name: str, days: int
    ) -> list[tuple[date, float]]:
        """Most recent ``days`` of ``(date, median_price)`` for one item (oldest first)."""
        rows = (
            await self._session.execute(
                select(PriceHistory.date, PriceHistory.median_price)
                .where(
                    PriceHistory.market_hash_name == name,
                    PriceHistory.game == game,
                )
                .order_by(PriceHistory.date.desc())
                .limit(days)
            )
        ).all()
        return [(d, float(p)) for d, p in reversed(rows)]

    @staticmethod
    def new(
        market_hash_name: str,
        game: str,
        day: date,
        median_price: float,
        volume: int,
        captured_at: datetime,
    ) -> PriceHistory:
        """Create a price-history row entity (no session state)."""
        return PriceHistory(
            market_hash_name=market_hash_name,
            game=game,
            date=day,
            median_price=median_price,
            volume=volume,
            captured_at=captured_at,
        )

    async def bulk_upsert(self, rows: list[PriceHistory]) -> int:
        """
        Upsert price history rows (batched to stay under asyncpg's 32767
        argument limit). Conflicts on ``(market_hash_name, game, date)``
        update ``median_price``, ``volume`` and ``captured_at`` in place.

        Args:
            rows: Price history rows.

        Returns:
            The number of affected rows.
        """
        if not rows:
            return 0

        affected = 0
        for i in range(0, len(rows), constants.BATCH_SIZE):
            chunk = rows[i : i + constants.BATCH_SIZE]
            stmt = insert(PriceHistory).values(
                [
                    {
                        "market_hash_name": r.market_hash_name,
                        "game": r.game,
                        "date": r.date,
                        "median_price": r.median_price,
                        "volume": r.volume,
                        "captured_at": r.captured_at,
                    }
                    for r in chunk
                ]
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["market_hash_name", "game", "date"],
                set_={
                    "median_price": stmt.excluded.median_price,
                    "volume": stmt.excluded.volume,
                    "captured_at": stmt.excluded.captured_at,
                },
            )
            result = await self._session.execute(stmt)
            affected += result.rowcount
        return affected

    async def delete_before(self, game: str, cutoff: date) -> int:
        """Delete all price-history rows for a game older than ``cutoff``."""
        result = await self._session.execute(
            delete(PriceHistory).where(
                PriceHistory.game == game,
                PriceHistory.date < cutoff,
            )
        )
        return result.rowcount
