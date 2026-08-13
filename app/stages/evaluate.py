"""Stage 4 - evaluate items: realistic + corrections -> filtered_by_evaluation_criteria."""

import logging

from app.core import UnitOfWork
from app.enums import Game
from app.services.evaluation_service import EvaluationService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    rate = await pipeline.marketdb.get_exchange_rate("UAH")
    if rate is None:
        raise RuntimeError("USD/UAH rate unavailable from MarketDB")
    async with UnitOfWork() as uow:
        service = EvaluationService(uow.evaluation, usd_per_uah=rate)
        affected = await service.run(game)
    logger.info(f"{game.value}: evaluate {affected} items")
