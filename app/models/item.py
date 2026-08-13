"""MarketDB item price snapshot (Stage 1: collect from MarketDB).

The natural composite key ``(market_hash_name, game)`` is the primary key.
``run_log_id`` is a foreign key to the collector stage run that produced
this row (provenance).
"""

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    String,
    func,
)

from app.db import MONEY, Base


class AllItemsFiltered(Base):
    """One row per item with its MarketDB stats (hours=168, USD)."""

    __tablename__ = "all_items_filtered"

    market_hash_name = Column(String(255), nullable=False)
    #: Game NAME (see ``app.enums.Game``), e.g. "Rust".
    game = Column(String(50), nullable=False)
    #: Collector stage run that collected this row (provenance).
    run_log_id = Column(
        Integer,
        ForeignKey("run_logs.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: Sales count over the 168h (weekly) window.
    sales = Column(Integer, nullable=False, default=0)
    #: Sales count over the 720h (monthly) window.
    sales_720h = Column(Integer, nullable=False, default=0)
    #: Median price in USD.
    median_price = Column(Float, nullable=False)
    #: Last sale price in USD.
    last_price = Column(MONEY)
    collected_at = Column(DateTime, nullable=False, default=func.now())

    __table_args__ = (
        PrimaryKeyConstraint("market_hash_name", "game", name="pk_items_marketdb_hash_game"),
    )
