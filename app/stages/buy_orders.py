"""Stage 5 - place Steam buy orders; keep my_buy_orders as a live mirror."""

import logging

from app.core import UnitOfWork
from app.enums import Game
from app.services.buy_order_service import BuyOrderService

logger = logging.getLogger(__name__)


async def run(pipeline, game: Game, run_log_id: int) -> None:
    # Skip items we already hold 2 of (my_sell_listings is a live mirror of
    # ownership) - we buy up to 2 copies per item.
    async with UnitOfWork() as uow:
        counts = await uow.sell_listings.owned_counts(game.value)
    skip = {name for name, cnt in counts.items() if cnt >= 2}

    # The service reconciles the orders with the filter: places new ones,
    # re-prices changed ones (cancel + place, same row), and deletes rows for
    # items no longer wanted (canceling on Steam).
    async with UnitOfWork() as uow:
        svc = BuyOrderService(
            pipeline.steam, pipeline.rate_service, uow.buy_orders, uow.evaluation,
            log_repo=uow.buy_order_log,
        )
        records = await svc.place_all(game, skip=skip)
    logger.info(f"{game.value}: buy orders active={len(records)}")
