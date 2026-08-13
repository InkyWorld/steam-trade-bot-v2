"""Stage 3 - collect full price history for the candidate items."""

import logging

from app.core import UnitOfWork
from app.enums import Game
from app.services.price_history_service import CollectPriceHistoryService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    async with UnitOfWork() as uow:
        items = await uow.items.get_all(game.value)
    service = CollectPriceHistoryService(pipeline.rate_service)
    items_done = await service.run(items, game)
    logger.info(f"{game.value}: price history {items_done} items done")
