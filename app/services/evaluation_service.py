"""Evaluation service (Stage 4): build filtered_by_evaluation_criteria."""

import logging
from collections import defaultdict
from datetime import timedelta

from app import constants
from app.config import settings
from app.core import now_utc
from app.enums import Game
from app.repositories.evaluation_repository import FilteredByEvaluationCriteriaRepository
from app.utils.pricing import (
    CorrectionConfig,
    CorrectionInputs,
    FilterConfig,
    median,
    price_correction,
    window_median,
)

logger = logging.getLogger(__name__)


class EvaluationService:
    """Build ``filtered_by_evaluation_criteria`` for one game from current data."""

    def __init__(self, repo: FilteredByEvaluationCriteriaRepository, usd_per_uah: float):
        self.repo = repo
        self.usd_per_uah = usd_per_uah

    async def run(self, game: Game) -> int:
        """Rebuild the first-filtered items table and return the row count."""
        cfg = FilterConfig(
            min_sales_per_week=settings.stage1.min_sales_per_week,
            min_sales_month=settings.stage1.min_sales_month,
            min_profit_pct=settings.trade.min_profit_pct,
            max_profit_pct=settings.trade.max_profit_pct,
            fee_rate=constants.SELL_FEE_RATE,
            realistic_window_days=constants.WINDOW_DAYS,
            bimodal_gap_threshold=constants.BIMODAL_GAP_THRESHOLD,
            fresh_spike_pct=constants.FRESH_SPIKE_PCT,
            upper_spike_ratio=constants.UPPER_SPIKE_RATIO,
            min_trend_ratio=constants.MIN_TREND_RATIO,
            max_trend_ratio=constants.MAX_TREND_RATIO,
            trend_horizon_days=constants.TREND_HORIZON_DAYS,
            max_3d_change_pct=constants.MAX_3D_CHANGE_PCT,
        )
        affected = await self.repo.refresh(game=game.value, cfg=cfg)
        corrected = await self._apply_price_corrections(game)
        logger.info(
            f"evaluate {game.value}: profit {settings.trade.min_profit_pct}-{settings.trade.max_profit_pct}%, "
            f"realistic={constants.WINDOW_DAYS}d blend (peak>={constants.PEAK_THRESHOLD}x90d), "
            f"sales>={settings.stage1.min_sales_per_week}/{settings.stage1.min_sales_month} "
            f"({affected} rows, corrected {corrected})"
        )
        return affected

    def _correction_config(self) -> CorrectionConfig:
        return CorrectionConfig(
            peak_threshold=constants.PEAK_THRESHOLD,
            spike_passed_ratio=constants.SPIKE_PASSED_RATIO,
            spike_inflated_ratio=constants.SPIKE_INFLATED_RATIO,
            spike_inflated_med30=constants.SPIKE_INFLATED_MED30,
            fresh_wave_ratio=constants.FRESH_WAVE_RATIO,
            fresh_wave_prev_ratio=constants.FRESH_WAVE_PREV_RATIO,
            forecast_min_days=constants.FORECAST_MIN_DAYS,
            forecast_slope_pct=constants.FORECAST_SLOPE_PCT,
            forecast_horizon_days=constants.FORECAST_HORIZON_DAYS,
            stale_pct=constants.STALE_PCT,
            spike_fade_ratio=constants.SPIKE_FADE_RATIO,
            stable_base_cv=constants.STABLE_BASE_CV,
            spike_fade_buffer=constants.SPIKE_FADE_BUFFER,
            bimod_over=constants.BIMOD_OVER,
            bimod_min_days=constants.BIMOD_MIN_DAYS,
        )

    async def _apply_price_corrections(self, game: Game) -> int:
        """Adjust the realistic price from the 90-day context (8 rules).

        The rule decision is pure math in ``utils.pricing.price_correction``.
        All corrections are applied first; rows whose final profit is below
        ``min_profit_pct`` are removed in one pass.
        """
        session = self.repo._session
        # The refresh left the new rows pending (autoflush is off); flush them
        # so the queries below read the freshly rebuilt table.
        await session.flush()
        rows = await self.repo.get_evaluated(game.value)
        if not rows:
            return 0
        by_item, today = await self._load_history(game, rows)
        cfg = self._correction_config()

        corrected = 0
        for row in rows:
            inp = self._correction_inputs(row, by_item, today)
            if inp is None:
                continue
            new_realistic, reason = price_correction(inp, cfg)
            if new_realistic is None:
                continue
            profit = (
                (new_realistic * (1 - constants.SELL_FEE_RATE) - row.buy_price)
                / row.buy_price
                * 100
            )
            row.realistic_sell_price = round(new_realistic, 4)
            row.profit_pct = round(profit, 2)
            corrected += 1
            logger.info(
                f"{game.value} {row.market_hash_name}: {reason} -> "
                f"realistic {new_realistic*self.usd_per_uah:.1f} грн"
            )

        await self._remove_unprofitable(game, rows)
        return corrected

    async def _load_history(
        self, game: Game, rows
    ) -> tuple[dict[str, dict], object]:
        """Recent price history grouped per item (date -> median price)."""
        names = [r.market_hash_name for r in rows]
        hist_rows = await self.repo.get_history(game.value, names)
        today = now_utc().date()
        by_item: dict[str, dict] = defaultdict(dict)
        for name, day, price in hist_rows:
            by_item[name][day] = price
        return by_item, today

    def _correction_inputs(self, row, by_item: dict, today) -> CorrectionInputs | None:
        """Window values for one item, or ``None`` when it has no history."""
        by_day = by_item.get(row.market_hash_name)
        if not by_day:
            return None
        pairs = sorted((d, p) for d, p in by_day.items())
        return CorrectionInputs(
            last3=window_median(pairs, today, 2, 0),
            last7=window_median(pairs, today, 6, 0),
            prev7=window_median(pairs, today, 13, 7),
            med14=window_median(pairs, today, 13, 0),
            med30=window_median(pairs, today, 29, 0),
            med90=median([p for d, p in pairs if d >= today - timedelta(days=89)]),
            last90=[p for d, p in pairs if d >= today - timedelta(days=89)],
            pairs=pairs,
            today=today,
            current_realistic=row.realistic_sell_price,
        )

    async def _remove_unprofitable(self, game: Game, rows) -> int:
        """Remove rows whose corrected profit fell below the minimum."""
        removed = 0
        for row in rows:
            if row.profit_pct is not None and row.profit_pct < settings.trade.min_profit_pct:
                await self.repo.delete(row)
                removed += 1
                logger.info(
                    f"{game.value} {row.market_hash_name}: profit {row.profit_pct:.1f}% < min, removed"
                )
        if removed:
            logger.info(f"{game.value}: removed {removed} rows below min profit")
        return removed
