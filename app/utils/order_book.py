"""Order book conversion + producer-consumer constants.BATCH_SIZE writer (Stage 2 helpers)."""

import asyncio
import logging
from typing import Any

from app import constants
from app.core import UnitOfWork
from app.models import OrderBookSnapshot
from app.repositories.order_book_repository import OrderBookSnapshotRepository

logger = logging.getLogger(__name__)


#: Price fields (minor units, account currency) converted to USD.
_PRICE_FIELDS = ("amtMaxBuyOrder", "amtMinSellOrder")
#: Flat ``[price, quantity, ...]`` arrays whose prices are converted to USD.
_LEVEL_ARRAYS = ("rgCompactBuyOrders", "rgCompactSellOrders")


def to_usd(raw: dict[str, Any], usd_per_uah: float) -> dict[str, Any]:
    """
    Convert an order book payload from the account currency (UAH) to USD.

    Prices arrive in minor units (e.g. ``43700`` = 437.00 UAH). Each price
    becomes ``(minor / 100) / usd_per_uah`` and ``eCurrency`` is set to the
    USD equivalent (1).

    Args:
        raw: The raw Steam order book JSON.
        usd_per_uah: UAH per 1 USD.

    Returns:
        A copy of the payload with prices converted to USD.
    """
    data = raw.get("data")
    if not isinstance(data, dict) or not usd_per_uah:
        return raw

    converted = dict(data)
    converted["eCurrency"] = 1  # USD
    for field in _PRICE_FIELDS:
        if converted.get(field) is not None:
            converted[field] = round((converted[field] / 100) / usd_per_uah, 4)

    for key in _LEVEL_ARRAYS:
        levels = converted.get(key) or []
        converted[key] = [
            round((levels[i] / 100) / usd_per_uah, 4) if i % 2 == 0 else levels[i]
            for i in range(len(levels))
        ]

    return {**raw, "data": converted}


class OrderBookWriter:
    """Producer-consumer constants.BATCH_SIZE writer for order book snapshots.

    Producers call ``put(snapshot)``; a single worker drains the queue and
    bulk-upserts batches in their own transactions. ``finish()`` waits for all
    queued snapshots and stops the worker.
    """

    _SENTINEL = object()

    def __init__(self) -> None:
        self._queue: asyncio.Queue = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())

    async def put(self, snapshot: OrderBookSnapshot) -> None:
        await self._queue.put(snapshot)

    async def finish(self) -> None:
        await self._queue.put(self._SENTINEL)
        await self._worker

    async def _run(self) -> None:
        batch: list[OrderBookSnapshot] = []
        while True:
            item = await self._queue.get()
            if item is self._SENTINEL:
                if batch:
                    await self._flush(batch)
                return
            batch.append(item)
            if len(batch) >= constants.BATCH_SIZE:
                await self._flush(batch)
                batch = []

    @staticmethod
    async def _flush(rows: list[OrderBookSnapshot]) -> None:
        async with UnitOfWork() as uow:
            await OrderBookSnapshotRepository(uow._session).bulk_upsert(rows)


class Progress:
    """Async-safe counter that logs progress every ``constants.BATCH_SIZE`` items."""

    def __init__(self, total: int) -> None:
        self._count = 0
        self._total = total
        self._lock = asyncio.Lock()

    @property
    def count(self) -> int:
        return self._count

    async def tick(self) -> None:
        async with self._lock:
            self._count += 1
            if self._count % constants.BATCH_SIZE == 0 or self._count == self._total:
                logger.info(f"Order books: {self._count}/{self._total} snapshots saved")
