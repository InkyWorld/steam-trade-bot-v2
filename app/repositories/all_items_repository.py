"""Repository for all_items_filtered."""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from app import constants
from app.dtos import MarketdbItemDTO
from app.models import AllItemsFiltered

#: Rows per INSERT - SQLite caps query arguments at 32766
#: (1000 rows x 7 params = 7000, well under the limit).


class AllItemsFilteredRepository:
    def __init__(self, session):
        self._session = session

    async def get_all(self, game: str) -> list[AllItemsFiltered]:
        """Return all MarketDB items for a game."""
        result = await self._session.execute(select(AllItemsFiltered).where(AllItemsFiltered.game == game))
        return list(result.scalars().all())

    async def delete_except(self, game: str, keep: set[str]) -> int:
        """Delete a game's items that are not in ``keep`` (stale rows)."""
        if not keep:
            stmt = delete(AllItemsFiltered).where(AllItemsFiltered.game == game)
        else:
            stmt = delete(AllItemsFiltered).where(
                AllItemsFiltered.game == game,
                AllItemsFiltered.market_hash_name.notin_(keep),
            )
        result = await self._session.execute(stmt)
        return result.rowcount

    async def bulk_upsert(self, items: list[MarketdbItemDTO], collected_at: datetime) -> int:
        """
        Upsert MarketDB price rows in batches, resolving conflicts on the
        composite primary key ``(market_hash_name, game)``.

        Args:
            items: MarketDB item DTOs.
            collected_at: Collection timestamp for every row.

        Returns:
            The total number of affected rows.
        """
        if not items:
            return 0
        rows = [item.model_dump() | {"collected_at": collected_at} for item in items]

        total = 0
        for i in range(0, len(rows), constants.BATCH_SIZE):
            chunk = rows[i : i + constants.BATCH_SIZE]
            stmt = insert(AllItemsFiltered).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=["market_hash_name", "game"],
                set_={
                    "sales": stmt.excluded.sales,
                    "sales_720h": stmt.excluded.sales_720h,
                    "median_price": stmt.excluded.median_price,
                    "last_price": stmt.excluded.last_price,
                    "collected_at": stmt.excluded.collected_at,
                },
            )
            result = await self._session.execute(stmt)
            total += result.rowcount
        return total
