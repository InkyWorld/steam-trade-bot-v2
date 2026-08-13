"""Pipeline orchestrator.

Runs the stages per game, sequentially, in stage-number order:
Stage 1 (items) -> 2 (order books) -> 3 (price history) -> 4 (evaluate) ->
5 (buy orders) -> 6 (trade confirm: match purchases, manage sells, complete
deals).

Each stage: opens a ``run_logs`` row, runs its work (all logs go to the single
``logs/bot.log`` file), then marks the row SUCCESSFUL/FAILED. Collection-stage
failures stop the game's remaining stages; non-critical ones are logged.
"""

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from app.clients.marketdb_client import MarketdbClient
from app.clients.rate_limiter import RateLimiter
from app.clients.steam_client import SteamClient
from app.config import settings
from app.core import UnitOfWork, now_utc
from app.enums import Game, Stage, StageStatus
from app.services.notification_service import NotificationService
from app.services.rate_service import RateService
from app.stages import STAGES

if TYPE_CHECKING:
    from app.stages import StageFn

logger = logging.getLogger(__name__)

#: Execution order (stage numbers 1..6).
STAGES_ORDER = [
    Stage.MARKETDB_ITEMS,
    Stage.ORDER_BOOKS,
    Stage.PRICE_HISTORY,
    Stage.EVALUATE,
    Stage.BUY_ORDERS,
    Stage.TRADE_CONFIRM,
]

#: A failure in these stages stops the game's remaining stages (the data
#: collection stages 1-4; the trading stages 5-6 are the goal).
COLLECTION_STAGES = {
    Stage.MARKETDB_ITEMS,
    Stage.ORDER_BOOKS,
    Stage.PRICE_HISTORY,
    Stage.EVALUATE,
}


class Pipeline:
    """Owns the shared clients and runs the stage pipeline per game."""

    def __init__(
        self,
        marketdb: MarketdbClient | None = None,
        steam: SteamClient | None = None,
    ) -> None:
        # Clients are injectable for tests.
        self.marketdb = marketdb or MarketdbClient()
        self.steam = steam or SteamClient(RateLimiter(settings.stage1.steam_search_rate_per_sec))
        self.rate_service = RateService(self.marketdb)
        self.notifier = NotificationService()

    async def close(self) -> None:
        await self.marketdb.close()
        await self.notifier.close()

    async def run(self, stages: set[Stage] | None = None, stop_event=None) -> None:
        """Ensure the exchange rate is cached, check auth, then run the pipeline.

        Args:
            stages: If given, run only these stages (in pipeline order).
            stop_event: Optional ``asyncio.Event`` - when set, the pipeline stops
                at the next game/stage boundary (graceful Ctrl+C shutdown).
        """
        rate = await self.rate_service.get_usd_to_uah_rate()
        if rate is None:
            logger.critical("USD/UAH rate unavailable from MarketDB - aborting pipeline")
            await self.notifier.send("⚠️ USD/UAH rate unavailable from MarketDB - pipeline aborted")
            await self.close()
            return
        logger.info(f"USD/UAH rate: {rate}")
        if not settings.steam.login_secure:
            logger.warning(
                "steam_login_secure is not set - price history / buy & sell orders will fail"
            )

        for game in Game:
            if stop_event is not None and stop_event.is_set():
                logger.info("pipeline stopped by user (Ctrl+C)")
                break
            logger.info(f"=== pipeline for {game.value} ===")
            await self._run_game(game, stages, stop_event)
        await self.close()

    async def _run_game(
        self, game: Game, stages: set[Stage] | None = None, stop_event=None
    ) -> None:
        """Run the stages in order; stop on the first collection-stage failure."""
        for stage in STAGES_ORDER:
            if stop_event is not None and stop_event.is_set():
                logger.info(f"{game.value}: stopped by user (Ctrl+C)")
                break
            if stages is not None and stage not in stages:
                continue
            success = await self._run_stage(game, stage)
            if not success and stage in COLLECTION_STAGES:
                logger.warning(f"{game.value}: collection stage {stage.value} failed, skipping rest")
                break

    async def _run_stage(self, game: Game, stage: Stage) -> bool:
        stage_fn: StageFn = STAGES[stage]
        async with UnitOfWork() as uow:
            run_id = await uow.run_logs.start(stage.value, game.value)

        # All logs go to the single logs/bot.log file (never deleted); on
        # failure the shared file path is recorded in the run_log row.
        log_path = str(Path(settings.logs_dir) / "bot.log")
        error: Exception | None = None
        try:
            await stage_fn(self, game, run_id)
        except Exception as e:
            logger.exception(f"{game.value} {stage.value} failed: {e}")
            error = e

        async with UnitOfWork() as uow:
            if error is not None:
                await uow.run_logs.finish(run_id, StageStatus.FAILED, now_utc(), log_path)
                logger.warning(f"{game.value} {stage.value}: FAILED (log at {log_path})")
                await self.notifier.send(f"❌ {game.value} {stage.value}: FAILED ({error})")
            else:
                await uow.run_logs.finish(run_id, StageStatus.SUCCESSFUL, now_utc())
                logger.info(f"{game.value} {stage.value}: SUCCESSFUL")
        return error is None
