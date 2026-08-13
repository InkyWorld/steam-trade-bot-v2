"""Service that places Steam buy orders for first-filtered items (Stage 5).

``my_buy_orders`` is a LIVE MIRROR of the active Steam buy orders: one row per
active order; rows are deleted when the order fills (Stage 6) or is canceled
(Stage 5). The ``buy_meta`` (evaluation + snapshots) on the row is the order's
decision context, copied into ``deal_history`` when it fills.

Flow per item (``place``): fetch fresh snapshots -> compute the bid -> check
it is still profitable -> persist the mirror row -> call Steam.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app import constants
from app.clients.steam_client import SteamClient
from app.config import settings
from app.dtos.buy_order import BuyMeta, EvaluationSnapshot
from app.enums import GAME_APPIDS, Game
from app.repositories.my_buy_order_repository import MyBuyOrderRepository
from app.services.rate_service import RateService
from app.utils.money import uah_to_minor

if TYPE_CHECKING:
    from app.models import FilteredByEvaluationCriteria, MyBuyOrder

logger = logging.getLogger(__name__)

#: How far above the current highest buy order to bid (UAH) - the minimum
#: Steam increment is 0.01.



@dataclass
class Snapshots:
    """Fresh order book + recent price history for one item (best effort)."""

    order_book: dict
    history: list


class BuyOrderService:
    """Reconcile Steam buy orders with the current filter; keep
    ``my_buy_orders`` in sync as a live mirror."""

    def __init__(
        self,
        steam_client: SteamClient,
        rate_service: RateService,
        repo: MyBuyOrderRepository,
        evaluation_repo,
        log_repo=None,
    ) -> None:
        self.steam_client = steam_client
        self.rate_service = rate_service
        self.repo = repo
        self.evaluation_repo = evaluation_repo
        self.log_repo = log_repo

    async def place_all(
        self, game: Game, skip: set[str] | None = None
    ) -> list[MyBuyOrder]:
        """Reconcile buy orders for a game with the current filter.

        Rows for items no longer wanted are canceled on Steam and deleted
        (the mirror only keeps active orders). Wanted items are placed or
        re-priced (cancel + place, same row).
        """
        skip = skip or set()
        items = await self.evaluation_repo.get_evaluated(game.value)
        rows = await self.repo.get_map(game.value)
        wanted = [i for i in items if i.market_hash_name not in skip]
        wanted_names = {i.market_hash_name for i in wanted}

        removed = await self._cancel_unwanted(game, rows, wanted_names)

        records: list[MyBuyOrder] = []
        for item in wanted:
            rec = await self.place(game, item, existing=rows.get(item.market_hash_name))
            if rec is not None:
                records.append(rec)

        logger.info(
            f"{game.value}: buy orders active={len(records)} removed={removed} "
            f"skipped={len(skip)}"
        )
        return records

    async def _cancel_unwanted(
        self, game: Game, rows: dict[str, MyBuyOrder], wanted_names: set[str]
    ) -> int:
        """Cancel and delete orders for items no longer wanted.

        If the cancel fails (the order already filled on Steam), the mirror row
        is KEPT - TRADE_CONFIRM must find it to match the purchase. Only rows
        whose Steam order was truly canceled are deleted here.
        """
        removed = 0
        for name, row in rows.items():
            if name in wanted_names:
                continue
            if not await self._cancel_order(row):
                logger.info(
                    f"{game.value} {name}: order may have filled - kept for trade_confirm"
                )
                continue
            await self.repo.delete(row)
            removed += 1
            logger.info(f"{game.value} {name}: buy order canceled (not wanted)")
        return removed

    async def _cancel_order(self, row: MyBuyOrder) -> bool:
        """Cancel one Steam order; returns True when canceled (or already gone)."""
        if not row.steam_buy_order_id:
            return True
        try:
            resp = await self.steam_client.cancel_buy_order(row.steam_buy_order_id)
            # success=1 means canceled; anything else (order already filled /
            # no longer active) means the row must survive for TRADE_CONFIRM.
            if resp and resp.get("success") == 1:
                row.steam_buy_order_id = None
                return True
            logger.warning(
                f"cancel buy order {row.steam_buy_order_id} not confirmed: {resp}"
            )
            return False
        except Exception as e:
            logger.warning(f"cancel buy order {row.steam_buy_order_id} failed: {e}")
            return False

    async def place(
        self,
        game: Game,
        item: FilteredByEvaluationCriteria,
        existing: MyBuyOrder | None = None,
    ) -> MyBuyOrder | None:
        """Place (or re-price) a buy order for one item.

        The bid is ``amtMaxBuyOrder + 0.01``. If the order book is unavailable
        or the bid would no longer be profitable, ``None`` is returned and
        nothing is placed.

        Args:
            game: Game the item belongs to.
            item: The evaluated item to buy.
            existing: The item's current mirror row, if any - it is updated in
                place (cancel old Steam order, place new, update the row).

        Returns:
            The active ``MyBuyOrder`` row, or ``None`` if skipped.
        """
        appid = GAME_APPIDS[game]
        rate = await self.rate_service.get_usd_to_uah_rate()
        snapshots = await self._fetch_snapshots(appid, item.market_hash_name)

        bid = self._bid_or_none(snapshots.order_book)
        if bid is None:
            logger.info(
                f"{game.value} {item.market_hash_name}: order book unavailable, skipping"
            )
            return None
        if not self._profitable_at(item, bid, rate):
            logger.info(
                f"{game.value} {item.market_hash_name}: bid {bid:.2f} UAH "
                f"is not profitable at the current market, skipping"
            )
            return None

        listing = await self._create_or_update_listing(item, existing, bid, rate, snapshots)
        if listing is None:
            # Old order already filled - the mirror row stays for TRADE_CONFIRM.
            return existing
        await self._place_steam(appid, item.market_hash_name, uah_to_minor(bid), listing)
        return listing

    async def _fetch_snapshots(self, appid: int, name: str) -> Snapshots:
        """Order book + history, fetched in parallel (best effort)."""

        async def safe(fetch, default):
            try:
                return await fetch()
            except Exception as e:
                logger.warning(f"snapshot failed for {name}: {e}")
                return default

        order_book, history = await asyncio.gather(
            safe(lambda: self.steam_client.get_order_book(appid, name), {}),
            safe(lambda: self.steam_client.get_price_history(appid, name), []),
        )
        return Snapshots(order_book=order_book, history=history)

    def _bid_or_none(self, snapshot_ob: dict) -> float | None:
        """Highest buy order + a tick (UAH); ``None`` when no usable order book."""
        try:
            max_buy_minor = float(snapshot_ob["data"]["amtMaxBuyOrder"])
        except (KeyError, TypeError, ValueError):
            return None
        max_buy_uah = max_buy_minor / 100.0
        if max_buy_uah <= 0:
            return None
        return max_buy_uah + constants.BUY_ORDER_MARGIN_UAH

    def _profitable_at(self, item: FilteredByEvaluationCriteria, bid_uah: float, rate: float) -> bool:
        """True if buying at ``bid_uah`` still keeps the filtered profit."""
        if not item.realistic_sell_price:
            return True
        realistic_uah = item.realistic_sell_price * rate
        profit = (
            (realistic_uah * (1 - constants.SELL_FEE_RATE) - bid_uah) / bid_uah * 100
        )
        return profit >= settings.trade.min_profit_pct

    async def _create_or_update_listing(
        self,
        item: FilteredByEvaluationCriteria,
        existing: MyBuyOrder | None,
        bid_uah: float,
        rate: float,
        snapshots: Snapshots,
    ) -> MyBuyOrder | None:
        """Create the mirror row, or re-price the existing one (same row).

        Returns ``None`` when the existing Steam order could not be canceled
        (it already filled) - the row is kept untouched so TRADE_CONFIRM can
        match the purchase, and no new order is placed.
        """
        buy_meta = BuyMeta(
            evaluation=EvaluationSnapshot.from_item(item),
            order_book_snapshot=snapshots.order_book or None,
            price_history_snapshot=snapshots.history[-constants.HISTORY_SNAPSHOT_LEN:] or None,
        ).to_dict()
        if existing is None:
            return self.repo.add_new(
                game=item.game,
                name=item.market_hash_name,
                quantity=1,
                bid_price_usd=round(bid_uah / rate, 4),
                buy_meta=buy_meta,
            )
        if not await self._cancel_order(existing):  # re-price: remove the old Steam order
            return None
        existing.quantity = 1
        existing.bid_price_usd = round(bid_uah / rate, 4)
        existing.buy_meta = buy_meta
        existing.error = None
        return existing

    async def _place_steam(
        self, appid: int, name: str, price_total_minor: int, listing: MyBuyOrder
    ) -> None:
        """Call Steam, record the order id / error on the listing."""
        try:
            resp = await self.steam_client.place_buy_order(
                appid, name, price_total_minor, quantity=1
            )
            if resp.get("success") == 1 and (
                resp.get("buy_orderid") or resp.get("purchase_result") == 1
            ):
                listing.steam_buy_order_id = str(resp.get("buy_orderid") or resp.get("id") or "")
                self._log_placement(listing)
                logger.info(f"{name}: buy order placed (order {listing.steam_buy_order_id})")
            elif resp.get("success") == 29:
                logger.warning(f"{name}: an active buy order already exists for this item")
            elif resp.get("need_confirmation"):
                confirmation = resp.get("confirmation") or {}
                listing.steam_buy_order_id = str(confirmation.get("confirmation_id") or "")
                logger.warning(
                    f"{name}: buy order needs Steam Guard confirmation "
                    f"({listing.steam_buy_order_id}); confirm it in the Steam app"
                )
            else:
                listing.error = json.dumps(resp, ensure_ascii=False)
                logger.warning(f"{name}: buy order rejected: {listing.error}")
        except Exception as e:
            listing.error = str(e)
            logger.warning(f"{name}: buy order failed: {e}")

    def _log_placement(self, listing: MyBuyOrder) -> None:
        """Append an immutable placement record so the buy meta survives the
        mirror row being deleted when the order fills or is canceled."""
        if self.log_repo is None:
            return
        self.log_repo.add(
            game=listing.game,
            name=listing.market_hash_name,
            steam_buy_order_id=listing.steam_buy_order_id,
            bid_price_usd=listing.bid_price_usd,
            buy_meta=listing.buy_meta,
        )
