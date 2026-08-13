"""Retry policy with a circuit breaker for Steam endpoints.

On a 429 the call is retried with a growing backoff (5s -> 10s -> ... up to
5 min), on a transient connection error (timeout/reset) with a short backoff.
After ``constants.MAX_CONSECUTIVE_FAILURES`` consecutive 429/connection failures the
circuit opens: further calls are rejected immediately for ``constants.CIRCUIT_COOLDOWN``
instead of retrying for hours, and a critical log is emitted.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app import constants

#: Substrings that mark a transient connection error.
_CONNECTION_ERRORS = (
    "Failed to connect",
    "Connection was reset",
    "timed out",
    "timeout",
    "Could not resolve host",
    "getaddrinfo failed",
)


class RetryPolicy:
    """Retries a fetch callable on 429/connection errors until success."""

    def __init__(self, logger: logging.Logger) -> None:
        self.logger = logger
        self._failures = 0
        self._open_until = 0.0

    async def call(self, fetch: Callable[[], Awaitable[Any]], *, item_name: str) -> Any:
        """Run ``fetch`` retrying on 429/connection errors.

        Args:
            fetch: Coroutine performing the HTTP request.
            item_name: Item name used in log messages.

        Returns:
            The fetched data, or ``None`` after giving up / circuit open.
        """
        if time.monotonic() < self._open_until:
            self.logger.critical(f"circuit breaker open, skipping request for {item_name}")
            return None

        attempts = 0
        while True:
            try:
                data = await fetch()
                self._failures = 0
                return data
            except Exception as e:
                msg = str(e)
                transient = "429" in msg or any(
                    token in msg for token in _CONNECTION_ERRORS
                )
                if not transient:
                    self.logger.warning(f"Failed {item_name}: {e}")
                    return None

                self._failures += 1
                if self._failures >= constants.MAX_CONSECUTIVE_FAILURES:
                    self._open_until = time.monotonic() + constants.CIRCUIT_COOLDOWN
                    self.logger.critical(
                        f"circuit breaker tripped after {self._failures} failures "
                        f"({item_name}); cooling down for {constants.CIRCUIT_COOLDOWN:.0f}s"
                    )
                    return None

                if "429" in msg:
                    attempts += 1
                    if attempts >= constants.MAX_429_ATTEMPTS:
                        self.logger.warning(f"Still 429 for {item_name}, giving up: {e}")
                        return None
                    backoff = min(constants.RETRY_429_BACKOFF_START * (2 ** (attempts - 1)), constants.RETRY_429_BACKOFF_MAX)
                    self.logger.warning(f"429 for {item_name}: backing off {backoff:.0f}s")
                    await asyncio.sleep(backoff)
                else:
                    attempts += 1
                    if attempts >= constants.MAX_CONNECTION_ATTEMPTS:
                        self.logger.warning(f"Still failing {item_name}, giving up: {e}")
                        return None
                    await asyncio.sleep(3 * attempts)
