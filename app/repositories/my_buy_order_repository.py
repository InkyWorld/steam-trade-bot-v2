"""Repository for my_buy_orders."""

from sqlalchemy import select

from app.models import MyBuyOrder


class MyBuyOrderRepository:
    def __init__(self, session):
        self._session = session

    async def add(self, row: MyBuyOrder) -> MyBuyOrder:
        self._session.add(row)
        await self._session.flush()
        return row

    def add_new(
        self,
        game: str,
        name: str,
        quantity: int,
        bid_price_usd: float,
        buy_meta: dict | None,
    ) -> MyBuyOrder:
        """Create an active buy-order mirror row (not flushed yet)."""
        row = MyBuyOrder(
            game=game,
            market_hash_name=name,
            placed_at=None,  # DB default
            quantity=quantity,
            bid_price_usd=bid_price_usd,
            buy_meta=buy_meta,
        )
        self._session.add(row)
        return row

    async def get_all(self, game: str) -> list[MyBuyOrder]:
        result = await self._session.execute(select(MyBuyOrder).where(MyBuyOrder.game == game))
        return list(result.scalars().all())

    async def get_map(self, game: str) -> dict[str, MyBuyOrder]:
        """Active buy-order rows keyed by item name (the mirror)."""
        return {r.market_hash_name: r for r in await self.get_all(game)}

    async def delete(self, row: MyBuyOrder) -> None:
        """Drop a mirror row (the order filled or was canceled)."""
        await self._session.delete(row)
