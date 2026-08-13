"""My sell listing вЂ” a live mirror of our owned items and sell listings.

One row per bought item (the sell-side inventory). Rows are deleted when the
item is sold (Stage 6); the full deal record lives in ``deal_history``.
``banned_to`` is when the 7-day market hold ends (the item cannot be listed
before that). ``status``: LISTED (a sell order is active) or MANUAL (the bot
does not touch it; sold by hand).
"""

from sqlalchemy import Column, DateTime, Float, Integer, String

from app.db import MONEY, Base


class MySellListing(Base):
    __tablename__ = "my_sell_listings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game = Column(String(50), nullable=False)
    market_hash_name = Column(String(255), nullable=False)

    # When and at what price we bought the item (from Steam myhistory).
    bought_at = Column(DateTime)
    buy_price_usd = Column(MONEY)
    #: When the 7-day market hold ends; cannot list before this time.
    banned_to = Column(DateTime)
    #: Steam inventory ids of the bought item (needed to place a sell order).
    asset_id = Column(String(40))
    context_id = Column(String(10))
    #: Steam sell listing id (when we have placed the sell order).
    steam_listing_id = Column(String(40))

    # LISTED / MANUAL.
    status = Column(String(10), nullable=False)

    # When we listed it and at what ask price.
    listed_at = Column(DateTime)
    sell_price_usd = Column(MONEY)
    #: Estimated profit % (with the sell fee): (sell*0.85 - buy)/buy * 100.
    estimated_profit_pct = Column(Float)
