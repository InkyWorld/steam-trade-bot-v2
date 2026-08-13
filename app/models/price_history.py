"""Price history (Stage 4: collect from Steam with cookie)."""

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    String,
    func,
)

from app.db import Base


class PriceHistory(Base):
    """
    Daily median-sale price history per item.

    Natural key ``(market_hash_name, game, date)`` вЂ” one row per item per
    day; re-collecting updates prices/volumes in place.
    """

    __tablename__ = "price_history"

    market_hash_name = Column(String(255), nullable=False)
    game = Column(String(50), nullable=False)
    date = Column(Date, nullable=False)
    median_price = Column(Float, nullable=False)  # USD
    volume = Column(Integer, nullable=False, default=0)
    captured_at = Column(DateTime, nullable=False, default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["market_hash_name", "game"],
            ["all_items_filtered.market_hash_name", "all_items_filtered.game"],
            ondelete="CASCADE",
            name="fk_price_history_item",
        ),
        PrimaryKeyConstraint("market_hash_name", "game", "date", name="pk_price_history"),
    )
