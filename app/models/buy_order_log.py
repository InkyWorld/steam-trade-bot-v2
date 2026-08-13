"""Buy order log — an immutable record of every buy order we place.

Unlike the live mirror ``my_buy_orders`` (rows are deleted when an order fills
or is canceled), this log KEEPS the placement record and its decision meta.
Stage 6 (TRADE_CONFIRM) reads the buy meta from here, so it survives a filled
order being removed from the mirror — even after a cancel that returned
``success=1``.
"""

from sqlalchemy import JSON, Column, DateTime, Float, Integer, String, func

from app.db import Base


class BuyOrderLog(Base):
    __tablename__ = "buy_order_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game = Column(String(50), nullable=False)
    market_hash_name = Column(String(255), nullable=False, index=True)
    #: Steam buy order id returned by the market at placement.
    steam_buy_order_id = Column(String(50))
    #: Bid price we were willing to pay, USD.
    bid_price_usd = Column(Float)
    placed_at = Column(DateTime, nullable=False, default=func.now())
    #: Buy decision meta (evaluation snapshot + order book/history at placement).
    buy_meta = Column(JSON)

    #: When the order filled (set by Stage 6 once matched to a purchase).
    filled_at = Column(DateTime)
