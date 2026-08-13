"""First-filtered item (Stage 4).

Items that pass the first filter: ``all_items_filtered.sales >= min_sales``,
the min sell order (for-sale-starting-at) is above the realistic sell price
(median of the collected price history), and profit % is
``>= min_profit_pct``, where profit is computed from the *realistic* sell
price (what the item actually trades for), not the listed sell order.
"""

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    String,
    func,
)

from app.db import Base


class FilteredByEvaluationCriteria(Base):
    """One row per item that passes the first filter (refreshed each run)."""

    __tablename__ = "filtered_by_evaluation_criteria"

    market_hash_name = Column(String(255), nullable=False)
    game = Column(String(50), nullable=False)
    sales = Column(Integer, nullable=False)
    #: Sum of daily volumes over the collected history window (30 days).
    monthly_sales = Column(Integer, nullable=False)
    #: Max buy order, USD.
    buy_price = Column(Float, nullable=False)
    #: Median of collected price history, USD (realistic 7-day sell price).
    realistic_sell_price = Column(Float, nullable=False)
    #: Min sell order ("for sale starting at"), USD.
    sell_order_price = Column(Float, nullable=False)
    profit_pct = Column(Float, nullable=False)
    filtered_at = Column(DateTime, nullable=False, default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["market_hash_name", "game"],
            ["all_items_filtered.market_hash_name", "all_items_filtered.game"],
            ondelete="CASCADE",
            name="fk_filtered_by_evaluation_criteria_item",
        ),
        PrimaryKeyConstraint("market_hash_name", "game", name="pk_filtered_by_evaluation_criteria"),
    )
