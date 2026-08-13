"""Stage 1 - collect items from MarketDB (or Steam search for other games)."""

import logging

from app.core import UnitOfWork
from app.enums import GAME_APPIDS, MARKETDB_SUPPORTED_APPIDS, Game
from app.services.collect_service import CollectMarketdbService
from app.services.steam_market_service import CollectSteamMarketService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    async with UnitOfWork() as uow:
        if GAME_APPIDS[game] in MARKETDB_SUPPORTED_APPIDS:
            service = CollectMarketdbService(pipeline.marketdb, uow.items)
            count = await service.run(game, run_log_id)
        else:
            rate = await pipeline.rate_service.get_usd_to_uah_rate()
            service = CollectSteamMarketService(pipeline.steam, uow.items, rate)
            count = await service.run(game, run_log_id)
    logger.info(f"{game.value}: collected {count} items")
