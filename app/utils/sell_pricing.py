"""Sell price computation for items in my_sell_listings (pure helper).

Strategy (in UAH), applied after the market hold has passed:
  1. Sell at the week's max price (without spikes) when it is ABOVE the
     realistic price and BELOW the cheapest seller (``week < min_sell``) -
     a fair ask between the market and the realistic floor.
  2. Otherwise, when the market is below the weekly max (``min_sell < week``),
     become the cheapest listing: sell at ``min_sell - 1`` UAH.
  3. If that ask would lose more than ``constants.MAX_LOSS_PCT`` (10%), the
     item is flagged ``MANUAL`` - the bot removes it from sale and the user
     sells it by hand.
"""

import logging
import statistics

from app import constants
from app.enums import ListingStatus

logger = logging.getLogger(__name__)

#: Sell order statuses.
STATUS_LISTED = ListingStatus.LISTED
STATUS_SOLD = ListingStatus.SOLD
STATUS_MANUAL = ListingStatus.MANUAL


def weekly_max_price(history_prices: list[float], spike_mult: float = 1.25) -> float | None:
    """Maximum price over the last week, ignoring sharp spikes (outliers).

    ``history_prices`` are the daily median prices (USD or UAH - the caller
    passes them consistently). A value is treated as a sharp spike when it
    exceeds the week's median by ``spike_mult`` (e.g. 1.25 = >25% above the
    median); spikes are excluded and the max of the remaining values is
    returned. ``None`` when there is no data.
    """
    prices = sorted(p for p in history_prices if p and p > 0)
    if not prices:
        return None
    m = statistics.median(prices)
    if m <= 0:
        return prices[-1]
    ceiling = m * spike_mult
    filtered = [p for p in prices if p <= ceiling]
    return filtered[-1] if filtered else prices[-1]


def sell_ladder_from_order_book(raw_data: dict) -> list[tuple[float, int]]:
    """Extract the sell ladder ``[(price_uah, qty), ...]`` from an order book.

    ``rgCompactSellOrders`` is a flat ``[price, qty, price, qty, ...]`` array
    in minor units, ascending by price.
    """
    levels: list[tuple[float, int]] = []
    flat = (raw_data.get("data") or {}).get("rgCompactSellOrders") or []
    for i in range(0, len(flat) - 1, 2):
        price = float(flat[i]) / 100.0
        qty = int(flat[i + 1])
        if price > 0:
            levels.append((price, qty))
    return levels


def profit_loss_pct(buy_price_uah: float, sell_price_uah: float, fee_rate: float | None = None) -> float | None:
    """Profit/loss % for a planned sell (net of the sell fee)."""
    if not buy_price_uah or not sell_price_uah:
        return None
    fee_rate = constants.SELL_FEE_RATE if fee_rate is None else fee_rate
    return (sell_price_uah * (1 - fee_rate) - buy_price_uah) / buy_price_uah * 100


def compute_sell_price_uah(
    buy_price_uah: float,
    sell_levels: list[tuple[float, int]],
    realistic_price_uah: float | None = None,
    week_price_uah: float | None = None,
) -> float | None:
    """Return the sell ask price (UAH), or ``None`` if there is no market.

    Ask selection:
      1. **Week** - when the weekly max (no spikes) is ABOVE the cheapest
         seller (``week > min_sell``), list at the weekly max.
      2. **Front** - otherwise (``week <= min_sell``), become the cheapest
         listing: ``min_sell - 1``.
      3. Without a usable weekly price or market, ``None`` is returned and the
         caller decides (e.g. MANUAL).

    Args:
        buy_price_uah: What we paid for the item (UAH).
        sell_levels: Ascending ``[(price_uah, qty), ...]`` sell ladder.
        realistic_price_uah: Unused (kept for the caller signature).
        week_price_uah: Max weekly price (no spikes) in UAH.
    """
    if buy_price_uah <= 0:
        return None
    if not week_price_uah or week_price_uah <= 0:
        return None
    min_sell = sell_levels[0][0] if sell_levels else None
    if min_sell is not None and week_price_uah > min_sell:
        return week_price_uah
    if min_sell is not None:
        return max(0.01, min_sell - 1)
    return week_price_uah
