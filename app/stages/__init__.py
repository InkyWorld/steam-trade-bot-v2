"""Stage registry: Stage -> stage function (pipeline, game, run_id)."""

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from app.enums import Game, Stage
from app.stages.buy_orders import run as buy_orders
from app.stages.evaluate import run as evaluate
from app.stages.marketdb_items import run as marketdb_items
from app.stages.order_books import run as order_books
from app.stages.price_history import run as price_history
from app.stages.trade_confirm import run as trade_confirm

if TYPE_CHECKING:
    from app.pipeline import Pipeline

StageFn = Callable[["Pipeline", Game, int], Awaitable[None]]

STAGES: dict[Stage, StageFn] = {
    Stage.MARKETDB_ITEMS: marketdb_items,
    Stage.ORDER_BOOKS: order_books,
    Stage.PRICE_HISTORY: price_history,
    Stage.EVALUATE: evaluate,
    Stage.BUY_ORDERS: buy_orders,
    Stage.TRADE_CONFIRM: trade_confirm,
}
