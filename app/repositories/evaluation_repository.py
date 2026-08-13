"""Repository for filtered_by_evaluation_criteria.

SQL (queries/upsert) and entity mapping only - the evaluation math lives in
``app.utils.pricing.evaluate_candidate``.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Float, cast, delete, func, select, tuple_

from app.core import now_utc
from app.models import (
    AllItemsFiltered,
    FilteredByEvaluationCriteria,
    OrderBookSnapshot,
    PriceHistory,
)
from app.utils.pricing import EvaluationResult, FilterConfig, evaluate_candidate

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    """An item with its order-book prices, ready for evaluation."""

    name: str
    game: str
    sales: int
    sales_month: int
    buy_price: float
    sell_price: float


class FilteredByEvaluationCriteriaRepository:
    def __init__(self, session):
        self._session = session

    async def refresh(self, game: str, cfg: FilterConfig) -> int:
        """Rebuild ``filtered_by_evaluation_criteria`` for one game.

        1. load the candidates (items + order-book prices);
        2. load their recent history;
        3. evaluate each candidate (pure math) and collect the passing rows;
        4. replace the game's rows.
        """
        today = now_utc().date()
        candidates = await self._candidates(game)
        history = await self._history_series(candidates, today - timedelta(days=31))

        rows = []
        for candidate in candidates:
            row = self._evaluate_row(candidate, history, cfg, today)
            if row is not None:
                rows.append(row)

        await self._replace(game, rows)
        logger.info(f"evaluation: {len(rows)} items inserted")
        return len(rows)

    # ---- loading ----

    async def _candidates(self, game: str) -> list[Candidate]:
        """Items with a non-empty order book (buy/sell prices)."""
        buy = cast(func.json_extract(OrderBookSnapshot.raw_data, "$.data.amtMaxBuyOrder"), Float)
        sell_order = cast(func.json_extract(OrderBookSnapshot.raw_data, "$.data.amtMinSellOrder"), Float)
        rows = (
            await self._session.execute(
                select(
                    AllItemsFiltered.market_hash_name,
                    AllItemsFiltered.game,
                    AllItemsFiltered.sales,
                    AllItemsFiltered.sales_720h,
                    buy.label("buy_price"),
                    sell_order.label("sell_order_price"),
                )
                .join(
                    OrderBookSnapshot,
                    (OrderBookSnapshot.market_hash_name == AllItemsFiltered.market_hash_name)
                    & (OrderBookSnapshot.game == AllItemsFiltered.game),
                )
                .where(
                    AllItemsFiltered.game == game,
                    buy.is_not(None),
                    sell_order.is_not(None),
                    buy > 0,
                )
            )
        ).all()
        return [
            Candidate(
                name=name, game=g, sales=sales, sales_month=sales_month,
                buy_price=buy_price, sell_price=sell_price,
            )
            for name, g, sales, sales_month, buy_price, sell_price in rows
        ]

    async def _history_series(
        self, candidates: list[Candidate], lookback_start
    ) -> dict[tuple, list[tuple]]:
        """History ``(date, median_price, volume)`` per item, keyed by ``(name, game)``."""
        names = [(c.name, c.game) for c in candidates]
        history_rows = (
            await self._session.execute(
                select(
                    PriceHistory.market_hash_name,
                    PriceHistory.game,
                    PriceHistory.date,
                    PriceHistory.median_price,
                    PriceHistory.volume,
                ).where(
                    tuple_(PriceHistory.market_hash_name, PriceHistory.game).in_(names),
                    PriceHistory.date >= lookback_start,
                )
            )
        ).all()
        series: dict[tuple, list[tuple]] = {}
        for name, g, d, mp, vol in history_rows:
            series.setdefault((name, g), []).append((d, mp, vol))
        return series

    # ---- evaluation / mapping ----

    def _evaluate_row(
        self,
        candidate: Candidate,
        history: dict[tuple, list[tuple]],
        cfg: FilterConfig,
        today,
    ) -> FilteredByEvaluationCriteria | None:
        """Evaluate one candidate; return its row, or ``None`` if it fails."""
        pts = history.get((candidate.name, candidate.game))
        if not pts:
            return None
        pts.sort(key=lambda p: p[0])

        result: EvaluationResult | None = evaluate_candidate(
            pts,
            candidate.buy_price,
            candidate.sell_price,
            candidate.sales,
            candidate.sales_month,
            cfg,
            today,
        )
        if result is None:
            return None
        return self._build_row(candidate, result)

    def _build_row(
        self, candidate: Candidate, result: EvaluationResult
    ) -> FilteredByEvaluationCriteria:
        """Map an evaluation result to the ORM row."""
        return FilteredByEvaluationCriteria(
            market_hash_name=candidate.name,
            game=candidate.game,
            sales=result.week_sales,
            monthly_sales=result.month_sales,
            buy_price=candidate.buy_price,
            realistic_sell_price=round(result.realistic_price, 4),
            sell_order_price=candidate.sell_price,
            profit_pct=round(result.profit_pct, 2),
            filtered_at=now_utc(),
        )

    # ---- persistence ----

    async def _replace(self, game: str, rows: list[FilteredByEvaluationCriteria]) -> None:
        """Delete the game's rows and insert the fresh ones."""
        await self._session.execute(
            delete(FilteredByEvaluationCriteria).where(FilteredByEvaluationCriteria.game == game)
        )
        if rows:
            self._session.add_all(rows)

    # ---- queries used by other stages ----

    async def get_by_name(self, name: str) -> FilteredByEvaluationCriteria | None:
        """Find one evaluated item by its market hash name."""
        return (
            await self._session.execute(
                select(FilteredByEvaluationCriteria).where(
                    FilteredByEvaluationCriteria.market_hash_name == name
                )
            )
        ).scalar_one_or_none()

    async def delete(self, row: FilteredByEvaluationCriteria) -> None:
        """Drop one evaluated row (removed after a price correction)."""
        await self._session.delete(row)

    async def get_realistic_map(self, game: str) -> dict[str, float]:
        """Realistic sell price per item for a game."""
        rows = (
            await self._session.execute(
                select(
                    FilteredByEvaluationCriteria.market_hash_name,
                    FilteredByEvaluationCriteria.realistic_sell_price,
                ).where(FilteredByEvaluationCriteria.game == game)
            )
        ).all()
        return {name: r for name, r in rows}

    async def get_evaluated(self, game: str) -> list[FilteredByEvaluationCriteria]:
        """All evaluated items for a game (the fresh mirror table)."""
        return list(
            (
                await self._session.execute(
                    select(FilteredByEvaluationCriteria).where(
                        FilteredByEvaluationCriteria.game == game
                    )
                )
            ).scalars()
        )

    async def get_history(
        self, game: str, names: list[str]
    ) -> list[tuple[str, object, float]]:
        """Price-history rows ``(name, date, median_price)`` for the items."""
        rows = (
            await self._session.execute(
                select(
                    PriceHistory.market_hash_name,
                    PriceHistory.date,
                    PriceHistory.median_price,
                ).where(
                    PriceHistory.game == game,
                    PriceHistory.market_hash_name.in_(names),
                )
            )
        ).all()
        return [(name, day, mp) for name, day, mp in rows]
