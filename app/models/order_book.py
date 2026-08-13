"""Order book snapshot (Stage 2: collect from Steam)."""

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKeyConstraint,
    PrimaryKeyConstraint,
    String,
)

from app.db import Base


class OrderBookSnapshot(Base):
    """
    Latest raw Steam order book snapshot per item.

    Primary key is ``(market_hash_name, game)`` — one snapshot per item.
    Re-collecting the same item updates ``captured_at`` and ``raw_data``
    in place.
    """

    __tablename__ = "order_book_snapshots"

    market_hash_name = Column(String(255), nullable=False)
    game = Column(String(50), nullable=False)
    captured_at = Column(DateTime, nullable=False)
    raw_data = Column(JSON, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["market_hash_name", "game"],
            ["all_items_filtered.market_hash_name", "all_items_filtered.game"],
            ondelete="CASCADE",
            name="fk_order_book_snapshots_item",
        ),
        PrimaryKeyConstraint("market_hash_name", "game", name="pk_order_book_snapshots"),
    )
