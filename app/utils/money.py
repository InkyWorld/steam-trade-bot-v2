"""Money conversion helpers."""

import math


def uah_to_minor(price_uah: float) -> int:
    """Convert UAH to minor units (kopecks), rounded up.

    Steam buy orders (``price_total``) and sell orders (``price``) use minor
    units of the account currency.
    """
    return math.ceil(round(price_uah * 100, 2))
