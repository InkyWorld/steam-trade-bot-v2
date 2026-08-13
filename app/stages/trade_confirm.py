"""Stage 6 - match purchases, manage sells, complete deals."""

import logging

from app.enums import Game
from app.services.trade_service import TradeConfirmService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    service = TradeConfirmService(pipeline.steam, pipeline.rate_service)
    await service.run(game)
