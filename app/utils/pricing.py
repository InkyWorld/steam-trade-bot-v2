"""Pure pricing math (no DB, no I/O) - realistic price and trend helpers.

Kept separate from repositories/services so it can be unit-tested without a
database.
"""

import statistics
from dataclasses import dataclass
from datetime import date, timedelta


def median(values: list[float]) -> float | None:
    """Median of non-empty list, ``None`` for empty."""
    return statistics.median(values) if values else None


def gap_midpoint(values: list[float], gap_threshold: float) -> float | None:
    """Midpoint of two clusters split by the largest gap in the sorted data."""
    if len(values) < 6:
        return None
    s = sorted(values)
    m = median(s)
    best_gap, best_i = 0.0, -1
    for i in range(len(s) - 1):
        g = s[i + 1] - s[i]
        if g > best_gap:
            best_gap, best_i = g, i
    if best_i < 0 or best_gap / m < gap_threshold:
        return None
    left, right = s[: best_i + 1], s[best_i + 1 :]
    if len(left) < 3 or len(right) < 3:
        return None
    frac = len(left) / len(s)
    if not (0.35 <= frac <= 0.65):
        return None
    return (median(left) + median(right)) / 2


def realistic(
    window: list[float],
    gap_threshold: float,
    buy_price: float,
    last3_med: float | None,
    med7: float | None,
    fresh_spike_pct: float,
    upper_spike_ratio: float,
    med30: float | None = None,
    prev7: float | None = None,
) -> float | None:
    """Realistic sell price.

    First, an upper-spike guard: if the upper cluster median is far above the
    window median (the item has spike days), the plain median is returned so
    the spike does not inflate the price. Otherwise, for a clear bimodal item
    the midpoint of the two clusters is used (unless the lower cluster sits
    at/below the buy order - then the upper cluster is used); if the last 3
    days are a fresh up-spike, the recent (7-day) level is used.

    Two additional guards avoid buying into an elevated week:

    * ``med30`` + week inflated: if the fresh-spike guard fires but the whole
      last week is well above the window median (``med7 > m * 1.1``), the
      7-day level is itself a spike - use the 30-day level instead.
    * ``med30`` + ``prev7`` mean reversion: when the window median is clearly
      above the 30-day median (``m > med30 * 1.1``) and the last week has
      already fallen back below the previous week, the rise did not hold -
      use the 30-day level.
    """
    m = median(window)
    if m is None:
        return None
    lower = median([v for v in window if v < m])
    upper = median([v for v in window if v >= m])

    if upper and upper / m > upper_spike_ratio:
        return m

    midpoint = gap_midpoint(window, gap_threshold)
    if midpoint is not None and lower is not None and upper is not None:
        if lower <= buy_price:
            return upper
        return midpoint

    if last3_med and med7 and (last3_med - med7) / med7 > fresh_spike_pct:
        if med30 and med7 > m * 1.1:
            return med30
        return med7

    # Fresh sustained rise: the last week is clearly above the previous week
    # (a fresh up-move) and still above the 30-day level. The realistic price
    # is then the level before the rise (prev7), not the inflated recent one.
    if (
        med30
        and prev7
        and med7
        and med7 > prev7 * 1.15
        and med7 > med30
    ):
        return prev7

    if (
        med30
        and prev7
        and med7
        and m > med30 * 1.1
        and med7 < prev7
    ):
        return med30
    return m


def window_median(pairs: list[tuple], today, d0: int, d1: int) -> float | None:
    """Median of prices in ``[today-d0, today-d1]`` inclusive."""
    return median(
        [p for d, p in pairs if today - timedelta(days=d0) <= d <= today - timedelta(days=d1)]
    )


def rel_slope(pairs: list[tuple]) -> float:
    """Linear regression slope relative to the median of the window."""
    n = len(pairs)
    if n < 4:
        return 0.0
    prices = [p for _, p in pairs]
    base = statistics.median(prices)
    if not base:
        return 0.0
    mx = (n - 1) / 2
    my = sum(prices) / n
    denom = sum((x - mx) ** 2 for x in range(n))
    if not denom:
        return 0.0
    slope = sum((x - mx) * (p - my) for x, p in zip(range(n), prices, strict=True)) / denom
    return slope / base


def cv(prices: list[float]) -> float:
    """Coefficient of variation - 0 for a stable base, high for volatility."""
    prices = [p for p in prices if p is not None]
    if len(prices) < 2:
        return 0.0
    mean = statistics.fmean(prices)
    if not mean:
        return 0.0
    return statistics.pstdev(prices) / mean


def change_3d_pct(pairs: list[tuple], today: date) -> float | None:
    """|median(last 3 days) - median(3 days before)| / prior * 100, or None."""
    recent3 = median([p for d, p in pairs if today - timedelta(days=2) <= d])
    prior3 = median(
        [
            p
            for d, p in pairs
            if today - timedelta(days=5) <= d < today - timedelta(days=2)
        ]
    )
    if not recent3 or not prior3:
        return None
    return abs(recent3 - prior3) / prior3 * 100


def trend_ratio(pairs: list[tuple], today: date, horizon_days: int) -> float | None:
    """``recent_window_median / prior_window_median``, or None."""
    recent_w = median(
        [p for d, p in pairs if today - timedelta(days=horizon_days - 1) <= d]
    )
    prior_w = median(
        [
            p
            for d, p in pairs
            if today - timedelta(days=2 * horizon_days - 1)
            <= d
            < today - timedelta(days=horizon_days - 1)
        ]
    )
    if not recent_w or not prior_w:
        return None
    return recent_w / prior_w


def linear_forecast(pairs: list[tuple], horizon: int) -> float:
    """Linear regression projection ``horizon`` days ahead from the last value."""
    n = len(pairs)
    prices = [p for _, p in pairs]
    mx = (n - 1) / 2
    my = sum(prices) / n
    denom = sum((x - mx) ** 2 for x in range(n))
    slope = (
        sum((x - mx) * (p - my) for x, p in zip(range(n), prices, strict=True)) / denom
        if denom
        else 0.0
    )
    return pairs[-1][1] + slope * horizon


@dataclass(frozen=True)
class CorrectionConfig:
    """Thresholds for the price-correction rules (from settings)."""

    peak_threshold: float
    spike_passed_ratio: float
    spike_inflated_ratio: float
    spike_inflated_med30: float
    fresh_wave_ratio: float
    fresh_wave_prev_ratio: float
    forecast_min_days: int
    forecast_slope_pct: float
    forecast_horizon_days: int
    stale_pct: float
    spike_fade_ratio: float
    stable_base_cv: float
    spike_fade_buffer: float
    bimod_over: float
    bimod_min_days: int


@dataclass(frozen=True)
class CorrectionInputs:
    """Window values for one item passed to ``price_correction``."""

    last3: float | None
    last7: float | None
    prev7: float | None
    med14: float | None
    med30: float | None
    med90: float | None
    last90: list[float]
    pairs: list[tuple]
    today: date
    current_realistic: float


def price_correction(
    inp: CorrectionInputs, cfg: CorrectionConfig
) -> tuple[float | None, str]:
    """Pick the realistic-price correction for an item (first match wins).

    Returns ``(new_realistic, rule_name)`` or ``(None, "")`` when no rule
    applies. Pure math only - no DB/IO.
    """
    last3, last7, prev7 = inp.last3, inp.last7, inp.prev7
    med14, med30, med90 = inp.med14, inp.med30, inp.med90
    if not last3 or not med90:
        return None, ""

    new: float | None = None
    reason = ""

    # 1. Fresh peak
    if last3 > med90 * cfg.peak_threshold:
        new, reason = med90, "peak"
    # 2. Spike passed
    elif med14 and last3 <= med90 and med14 > med90 * cfg.spike_passed_ratio:
        new, reason = med90, "spike passed"
    # 3. Spike-inflated med14 (spike only in the last 14 days)
    elif (
        med14
        and med30
        and med14 > med90 * cfg.spike_inflated_ratio
        and med30 <= med90 * cfg.spike_inflated_med30
    ):
        new, reason = med90, "spike-med14"
    # 4. Fresh wave: this week is a new elevation
    elif (
        last7
        and prev7
        and last7 > med90 * cfg.fresh_wave_ratio
        and last7 > prev7 * cfg.fresh_wave_prev_ratio
    ):
        new, reason = med90, "fresh wave"
    # 5. Steep fall: linear forecast
    elif len(inp.pairs) >= cfg.forecast_min_days:
        w30 = [x for x in inp.pairs if inp.today - timedelta(days=29) <= x[0] <= inp.today]
        w14 = [x for x in inp.pairs if inp.today - timedelta(days=13) <= x[0] <= inp.today]
        if len(w30) >= 15 and len(w14) >= 8:
            s30 = rel_slope(w30)
            s14 = rel_slope(w14)
            if s30 < -cfg.forecast_slope_pct and s14 < -cfg.forecast_slope_pct:
                forecast = linear_forecast(w30, cfg.forecast_horizon_days)
                if 0 < forecast < inp.current_realistic * (1 - cfg.stale_pct):
                    new, reason = forecast, "fall forecast"
    # 6. Spike fading to a stable base
    if (
        new is None
        and med14
        and med90
        and med14 > med90 * cfg.spike_fade_ratio
        and cv(inp.last90) < cfg.stable_base_cv
    ):
        new, reason = med90 * (1 + cfg.spike_fade_buffer), "spike fade"
    # 7. Stale high: use the current level
    if new is None and last7 and last7 < inp.current_realistic * (1 - cfg.stale_pct):
        new, reason = last7, "stale high"
    # 8. Bimodal upper (established)
    if new is None and med14:
        upper = median(
            [p for d, p in inp.pairs if inp.today - timedelta(days=13) <= d and p >= med14]
        )
        mid = (med14 + upper) / 2 if upper else None
        days_up = (
            sum(1 for d, p in inp.pairs if inp.today - timedelta(days=13) <= d and p >= mid)
            if mid
            else 0
        )
        if (
            upper
            and last7
            and upper > inp.current_realistic * cfg.bimod_over
            and last7 >= mid
            and days_up >= cfg.bimod_min_days
        ):
            new, reason = upper, "bimodal upper"
    return new, reason


@dataclass(frozen=True)
class FilterConfig:
    """Evaluation thresholds (from settings), grouped to keep signatures short."""

    min_sales_per_week: int
    min_sales_month: int
    min_profit_pct: float
    max_profit_pct: float
    fee_rate: float
    realistic_window_days: int
    bimodal_gap_threshold: float
    fresh_spike_pct: float
    upper_spike_ratio: float
    min_trend_ratio: float
    max_trend_ratio: float
    trend_horizon_days: int
    max_3d_change_pct: float


@dataclass(frozen=True)
class EvaluationResult:
    """What passed the evaluation for one item (to be stored by the repo)."""

    realistic_price: float
    profit_pct: float
    week_sales: int
    month_sales: int


def evaluate_candidate(
    pts: list[tuple],
    buy_price: float,
    sell_price: float,
    sales: int,
    sales_month: int,
    cfg: FilterConfig,
    today: date,
) -> EvaluationResult | None:
    """Evaluate one candidate item (pure math, no DB/IO).

    Args:
        pts: ``(date, median_price, volume)`` history points.
        buy_price, sell_price: Order-book buy/sell prices (USD).
        sales, sales_month: Stage-1 sales (0 for Steam-search games - the real
            sales are derived from the history volume).
        cfg: Evaluation thresholds.
        today: Reference date.

    Returns:
        The evaluation result, or ``None`` when the item fails a filter.
    """
    window = [
        mp for d, mp, _ in pts if d >= today - timedelta(days=cfg.realistic_window_days - 1)
    ]
    if len(window) < 5:
        return None

    last3_med = median([mp for d, mp, _ in pts if d >= today - timedelta(days=2)])
    med7 = median([mp for d, mp, _ in pts if d >= today - timedelta(days=6)])
    prev7 = median(
        [mp for d, mp, _ in pts if today - timedelta(days=13) <= d < today - timedelta(days=6)]
    )
    med30 = median(
        [mp for d, mp, _ in pts if d >= today - timedelta(days=29)]
    )
    realistic_price = realistic(
        window,
        cfg.bimodal_gap_threshold,
        buy_price,
        last3_med,
        med7,
        cfg.fresh_spike_pct,
        cfg.upper_spike_ratio,
        med30,
        prev7,
    )
    if realistic_price is None:
        return None

    prices = [(d, mp) for d, mp, _ in pts]
    change_3d = change_3d_pct(prices, today)
    if change_3d is None or change_3d > cfg.max_3d_change_pct:
        return None
    trend = trend_ratio(prices, today, cfg.trend_horizon_days)
    if trend is None or not (cfg.min_trend_ratio <= trend <= cfg.max_trend_ratio):
        return None
    if sell_price <= realistic_price:
        return None

    profit_pct = (realistic_price * (1 - cfg.fee_rate) - buy_price) / buy_price * 100
    if not (cfg.min_profit_pct <= profit_pct <= cfg.max_profit_pct):
        return None

    # Steam-search games have no Stage-1 sales - derive them from the history
    # volume and apply the sales thresholds here.
    week_sales, month_sales = sales, sales_month
    if sales == 0 and sales_month == 0:
        week_start = today - timedelta(days=6)
        month_start = today - timedelta(days=29)
        week_sales = sum(vol for d, _, vol in pts if d >= week_start)
        month_sales = sum(vol for d, _, vol in pts if d >= month_start)
        if week_sales < cfg.min_sales_per_week or month_sales < cfg.min_sales_month:
            return None

    return EvaluationResult(
        realistic_price=realistic_price,
        profit_pct=profit_pct,
        week_sales=week_sales,
        month_sales=month_sales,
    )
