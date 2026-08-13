"""Repository for order_book_snapshots."""

from datetime import datetime

from sqlalchemy.dialects.sqlite import insert

from app import constants
from app.models import OrderBookSnapshot


class OrderBookSnapshotRepository:
    def __init__(self, session):
        self._session = session

    @staticmethod
    def new(
        market_hash_name: str, game: str, captured_at: datetime, raw_data: dict
    ) -> OrderBookSnapshot:
        """Create a snapshot entity (no session state)."""
        return OrderBookSnapshot(
            market_hash_name=market_hash_name,
            game=game,
            captured_at=captured_at,
            raw_data=raw_data,
        )

    async def bulk_upsert(self, rows: list[OrderBookSnapshot]) -> int:
        """
        Upsert order book snapshots (batched to stay under asyncpg's
        32767 argument limit). Conflicts on ``(market_hash_name, game)``
        update ``captured_at`` and ``raw_data`` in place.

        Args:
            rows: Snapshots to upsert.

        Returns:
            The number of affected rows.
        """
        if not rows:
            return 0

        constants.BATCH_SIZE = 1000
        affected = 0
        for i in range(0, len(rows), constants.BATCH_SIZE):
            chunk = rows[i : i + constants.BATCH_SIZE]
            stmt = insert(OrderBookSnapshot).values(
                [
                    {
                        "market_hash_name": r.market_hash_name,
                        "game": r.game,
                        "captured_at": r.captured_at,
                        "raw_data": r.raw_data,
                    }
                    for r in chunk
                ]
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["market_hash_name", "game"],
                set_={
                    "captured_at": stmt.excluded.captured_at,
                    "raw_data": stmt.excluded.raw_data,
                },
            )
            result = await self._session.execute(stmt)
            affected += result.rowcount
        return affected
