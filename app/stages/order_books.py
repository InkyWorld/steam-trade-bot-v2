"""Stage 2 - collect order book snapshots for the candidate items."""

import logging

from app.core import UnitOfWork
from app.enums import Game
from app.services.order_book_service import CollectOrderBooksService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    async with UnitOfWork() as uow:
        items = await uow.items.get_all(game.value)
    service = CollectOrderBooksService(pipeline.rate_service)
    count = await service.run(items, game)
    logger.info(f"{game.value}: collected {count} order books")
