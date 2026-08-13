"""Unit of Work: transaction + repositories."""

from datetime import UTC, datetime
from functools import cached_property

from app.db import AsyncSessionLocal


def now_utc() -> datetime:
    """Return the current UTC time as a naive datetime (schema uses naive columns)."""
    return datetime.now(UTC).replace(tzinfo=None)


class UnitOfWork:
    """Owns a session (created on enter) and exposes repositories bound to it."""

    def __init__(self):
        self._session = None

    async def __aenter__(self) -> "UnitOfWork":
        self._session = AsyncSessionLocal()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None:
            await self.rollback()
        else:
            await self.commit()
        await self.close()

    @cached_property
    def items(self):
        from app.repositories.all_items_repository import AllItemsFilteredRepository

        return AllItemsFilteredRepository(self._session)

    @cached_property
    def run_logs(self):
        from app.repositories.run_log_repository import RunLogRepository

        return RunLogRepository(self._session)

    @cached_property
    def evaluation(self):
        from app.repositories.evaluation_repository import (
            FilteredByEvaluationCriteriaRepository,
        )

        return FilteredByEvaluationCriteriaRepository(self._session)

    @cached_property
    def sell_listings(self):
        from app.repositories.my_sell_listing_repository import MySellListingRepository

        return MySellListingRepository(self._session)

    @cached_property
    def buy_orders(self):
        from app.repositories.my_buy_order_repository import MyBuyOrderRepository

        return MyBuyOrderRepository(self._session)

    @cached_property
    def buy_order_log(self):
        from app.repositories.buy_order_log_repository import BuyOrderLogRepository

        return BuyOrderLogRepository(self._session)

    @cached_property
    def deals(self):
        from app.repositories.deal_history_repository import DealHistoryRepository

        return DealHistoryRepository(self._session)

    @cached_property
    def price_history(self):
        from app.repositories.price_history_repository import PriceHistoryRepository

        return PriceHistoryRepository(self._session)

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()

    async def close(self) -> None:
        await self._session.close()
