"""Order book collector service (Stage 2)."""

import asyncio
import logging
from typing import TYPE_CHECKING

from app.clients.rate_limiter import RateLimiter
from app.clients.steam_client import SteamClient
from app.config import settings
from app.core import now_utc
from app.enums import GAME_APPIDS, Game
from app.repositories.order_book_repository import OrderBookSnapshotRepository
from app.services.rate_service import RateService
from app.utils.order_book import OrderBookWriter, Progress, to_usd

if TYPE_CHECKING:
    from app.models import AllItemsFiltered

logger = logging.getLogger(__name__)


class CollectOrderBooksService:
    """Fetch the Steam order book for every item and store raw snapshots."""

    def __init__(self, rate_service: RateService) -> None:
        self.rate_service = rate_service
        self.rate_limiter = RateLimiter(settings.stage2.rate_per_sec)
        self.steam_client = SteamClient(self.rate_limiter)

    async def run(self, items: list["AllItemsFiltered"], game: Game) -> int:
        """
        Collect order books for all items.

        Rate is capped at ``settings.stage2.rate_per_sec`` requests per
        second, with ``settings.stage2.concurrency`` in flight. Snapshots
        are buffered and inserted in batches. Order book prices (account
        currency, UAH) are converted to USD using the cached rate.

        Args:
            items: Items to snapshot.
            game: Game (for the Steam App ID).

        Returns:
            Number of snapshots saved.
        """
        usd_per_uah = await self.rate_service.get_usd_to_uah_rate()
        logger.info(
            f"{game.value}: collecting order books for {len(items)} items (rate {usd_per_uah})"
        )

        semaphore = asyncio.Semaphore(settings.stage2.concurrency)
        writer = OrderBookWriter()
        progress = Progress(len(items))
        captured_at = now_utc()

        async def fetch_one(item: "AllItemsFiltered") -> None:
            async with semaphore:
                raw = await self.steam_client.get_order_book(
                    GAME_APPIDS[game], item.market_hash_name
                )
                if raw is None:
                    return

                snapshot = OrderBookSnapshotRepository.new(
                    market_hash_name=item.market_hash_name,
                    game=item.game,
                    captured_at=captured_at,
                    raw_data=to_usd(raw, usd_per_uah) if usd_per_uah else raw,
                )
                await writer.put(snapshot)
                await progress.tick()

        await asyncio.gather(*(fetch_one(item) for item in items))
        await writer.finish()

        logger.info(f"{game.value}: order book collection finished ({progress.count} snapshots)")
        return progress.count
