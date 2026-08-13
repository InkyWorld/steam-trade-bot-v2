"""Price history collector service (Stage 3)."""

import asyncio
import logging
import statistics
from datetime import date, timedelta
from typing import TYPE_CHECKING

from app import constants
from app.clients.rate_limiter import RateLimiter
from app.clients.steam_client import SteamClient
from app.config import settings
from app.core import UnitOfWork, now_utc
from app.enums import GAME_APPIDS, Game
from app.repositories.price_history_repository import PriceHistoryRepository
from app.services.rate_service import RateService
from app.utils.dates import parse_steam_date

if TYPE_CHECKING:
    from app.models import AllItemsFiltered, PriceHistory

logger = logging.getLogger(__name__)



class CollectPriceHistoryService:
    """Fetch Steam price history for all items (converted to USD)."""

    def __init__(self, rate_service: RateService) -> None:
        self.rate_service = rate_service
        self.rate_limiter = RateLimiter(settings.stage3.rate_per_sec)
        self.steam_client = SteamClient(self.rate_limiter)

    async def run(self, items: list["AllItemsFiltered"], game: Game) -> int:
        """
        Collect daily price history for all items - the last
        ``constants.PRICE_HISTORY_DAYS`` (90) days, which is all the realistic
        pricing uses. Older history is not fetched, keeping the request small.

        Requires ``settings.steam.login_secure`` (the Steam cookie). Prices
        come in UAH and are converted to USD via the cached rate.

        Args:
            items: Items to collect history for.
            game: Game (for the Steam App ID).

        Returns:
            Number of items processed.
        """
        if not settings.steam.login_secure:
            raise RuntimeError("steam_login_secure is not set; cannot collect price history")

        usd_per_uah = await self.rate_service.get_usd_to_uah_rate()
        logger.info(
            f"{game.value}: collecting price history for {len(items)} items "
            f"(last {constants.PRICE_HISTORY_DAYS} days, rate {usd_per_uah})"
        )

        semaphore = asyncio.Semaphore(settings.stage2.concurrency)
        buffer: list[PriceHistory] = []
        done = 0
        lock = asyncio.Lock()

        async def flush() -> None:
            nonlocal buffer
            if not buffer:
                return
            rows, buffer = buffer, []
            async with UnitOfWork() as uow:
                await PriceHistoryRepository(uow._session).bulk_upsert(rows)

        async def process(item: "AllItemsFiltered") -> None:
            nonlocal done
            async with semaphore:
                entries = await self.steam_client.get_price_history(
                    GAME_APPIDS[game],
                    item.market_hash_name,
                    days=constants.PRICE_HISTORY_DAYS,
                )
                if not entries:
                    return

                captured_at = now_utc()
                day_agg = self._aggregate_daily(entries, usd_per_uah)
                rows = [
                    PriceHistoryRepository.new(
                        market_hash_name=item.market_hash_name,
                        game=item.game,
                        day=day,
                        median_price=round(statistics.median(prices), 4),
                        volume=vol,
                        captured_at=captured_at,
                    )
                    for day, (prices, vol) in day_agg.items()
                ]

                async with lock:
                    buffer.extend(rows)
                    done += 1
                    if done % constants.BATCH_SIZE == 0:
                        logger.info(f"Price history: {done}/{len(items)} items done")
                    if len(buffer) >= constants.BATCH_SIZE:
                        await flush()

        await asyncio.gather(*(process(item) for item in items))
        await flush()

        # Drop anything older than the kept window - the realistic formula
        # only reads the last 90 days.
        cutoff = now_utc().date() - timedelta(days=constants.PRICE_HISTORY_DAYS)
        async with UnitOfWork() as uow:
            removed = await PriceHistoryRepository(uow._session).delete_before(
                game.value, cutoff
            )
        logger.info(
            f"{game.value}: price history finished ({done} items, "
            f"{removed} old rows purged)"
        )
        return done

    @staticmethod
    def _aggregate_daily(
        entries: list[dict], usd_per_uah: float
    ) -> dict[date, tuple[list[float], int]]:
        """Group Steam's hourly points into per-day ``(prices, volume)``.

        Steam can return several points per day; volume is summed and the
        price is later the day's median.
        """
        day_agg: dict[date, tuple[list[float], int]] = {}
        for entry in entries:
            day = parse_steam_date(entry["date"])
            if day is None:
                continue
            price = entry["price"] / usd_per_uah if usd_per_uah else entry["price"]
            prices, vol = day_agg.get(day, ([], 0))
            prices.append(price)
            vol += int(entry["volume"])
            day_agg[day] = (prices, vol)
        return day_agg


