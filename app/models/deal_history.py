"""Deal history вЂ” a complete record of each bought and sold item.

Buy half is written when the purchase fills (Stage 6A): price, realistic,
profit estimate, min/max price band from the buy order book, and the buy meta.
Sell half completes it when the item is sold (Stage 6C): sell price, sell meta
and the final profit/loss.
"""

from sqlalchemy import JSON, Column, DateTime, Float, Integer, String

from app.db import MONEY, Base


class DealHistory(Base):
    __tablename__ = "deal_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game = Column(String(50), nullable=False)
    market_hash_name = Column(String(255), nullable=False)

    # ---- Buy side ----
    #: Steam asset id (uniquely identifies the bought item).
    asset_id = Column(String(40))
    bought_at = Column(DateTime)
    buy_price_usd = Column(MONEY)
    #: Realistic sell price at buy time (USD).
    realistic_sell_price_usd_at_buy_moment = Column(MONEY)
    #: Estimated profit % at buy time.
    estimated_profit_pct = Column(Float)
    #: Buy decision meta (evaluation snapshot + buy order book/history).
    buy_meta = Column(JSON)

    # ---- Sell side ----
    sold_at = Column(DateTime)
    sell_price_usd = Column(MONEY)
    #: Sell decision meta (sell order book + ladder level chosen).
    sell_meta = Column(JSON)
    real_profit_usd = Column(MONEY)
    real_profit_pct = Column(Float)
