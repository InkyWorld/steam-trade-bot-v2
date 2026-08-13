"""DTOs for the buy-order decision context (stored in ``my_buy_orders.buy_meta``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import FilteredByEvaluationCriteria


@dataclass(frozen=True)
class EvaluationSnapshot:
    """Stage-4 evaluation of the item at order time."""

    sales: int
    monthly_sales: int
    buy_price: float
    realistic_sell_price: float
    sell_order_price: float
    profit_pct: float
    filtered_at: str | None

    @classmethod
    def from_item(cls, item: FilteredByEvaluationCriteria) -> EvaluationSnapshot:
        return cls(
            sales=item.sales,
            monthly_sales=item.monthly_sales,
            buy_price=item.buy_price,
            realistic_sell_price=item.realistic_sell_price,
            sell_order_price=item.sell_order_price,
            profit_pct=item.profit_pct,
            filtered_at=item.filtered_at.isoformat() if item.filtered_at else None,
        )

    def to_dict(self) -> dict:
        return {
            "sales": self.sales,
            "monthly_sales": self.monthly_sales,
            "buy_price": self.buy_price,
            "realistic_sell_price": self.realistic_sell_price,
            "sell_order_price": self.sell_order_price,
            "profit_pct": self.profit_pct,
            "filtered_at": self.filtered_at,
        }


@dataclass(frozen=True)
class BuyMeta:
    """Order decision context: evaluation + snapshots at placement time."""

    evaluation: EvaluationSnapshot
    order_book_snapshot: dict | None
    price_history_snapshot: list | None

    def to_dict(self) -> dict:
        return {
            "evaluation": self.evaluation.to_dict(),
            "order_book_snapshot": self.order_book_snapshot,
            "price_history_snapshot": self.price_history_snapshot,
        }
