"""Fixed-rate request limiter (pacing only).

``acquire()`` waits until the next allowed slot at ``max_rate`` requests per
second. Retrying on 429/connection errors is the job of ``RetryPolicy``
(``app.utils.retry``), not the limiter.
"""

import asyncio
import time


class RateLimiter:
    """Fixed-rate limiter that paces calls to ``acquire()``."""

    def __init__(self, max_rate: float = 25):
        self._max_rate = float(max_rate)
        self._next_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def rate(self) -> float:
        return self._max_rate

    async def acquire(self) -> None:
        """Wait for the next slot at the fixed rate."""
        async with self._lock:
            now = time.monotonic()
            wait = self._next_at - now
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_at = time.monotonic() + 1.0 / self._max_rate
