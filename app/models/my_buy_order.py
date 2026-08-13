"""My buy order вЂ” a live mirror of our active Steam buy orders.

One row per ACTIVE buy order; rows are deleted when the order fills (Stage 6)
or is canceled (Stage 5). ``evaluation`` and the snapshots are the order's
decision context (copied into ``deal_history`` when the order fills) вЂ” not a
history log.
"""

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, func

from app.db import MONEY, Base


class MyBuyOrder(Base):
    """A buy order currently placed on Steam for the bot's strategy."""

    __tablename__ = "my_buy_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game = Column(String(50), nullable=False)
    market_hash_name = Column(String(255), nullable=False)
    placed_at = Column(DateTime, nullable=False, default=func.now())
    quantity = Column(Integer, nullable=False, default=1)
    #: Bid price (the item price we are willing to pay), USD.
    bid_price_usd = Column(MONEY)
    #: Steam buy order id returned by the market.
    steam_buy_order_id = Column(String(50))
    #: Buy decision meta (JSONB): evaluation snapshot, order book and price
    #: history snapshots taken at placement time - copied into deal_history
    #: when the order fills.
    buy_meta = Column(JSON)
    error = Column(Text)
