"""Stage 6 - confirm purchases, manage sells, complete deals.

Parts:
A. Match our purchases from the market history: the buy-order mirror row is
   filled - its ``buy_meta`` is copied to ``deal_history`` FIRST, then the row
   is deleted; a sell listing (with the 7-day ban) and the deal buy-half are
   created.
B. Manage sell orders after the ban and reconcile the sell mirror with Steam.
C. Detect sales: the deal is completed first (sell half + real profit), then
   the ``my_sell_listings`` row is dropped.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from app import constants
from app.clients.steam_client import SteamClient
from app.config import settings
from app.core import UnitOfWork, now_utc
from app.enums import GAME_APPIDS, Game
from app.services.notification_service import NotificationService
from app.services.rate_service import RateService
from app.utils.money import uah_to_minor
from app.utils.sell_pricing import (
    STATUS_LISTED,
    STATUS_MANUAL,
    compute_sell_price_uah,
    profit_loss_pct,
    sell_ladder_from_order_book,
    weekly_max_price,
)

if TYPE_CHECKING:
    from app.models import MySellListing

logger = logging.getLogger(__name__)

_notifier = NotificationService()



@dataclass(frozen=True)
class TradeContext:
    """Shared state for the three parts of Stage 6."""

    game: Game
    appid: int
    rate: float
    purchases: dict
    assets_map: dict
    our_steamid: str
    filtered_realistic: dict[str, float]
    #: ``new_id`` (post-sale asset id) of items we already SOLD, per history.
    sold_asset_ids: frozenset[str] = frozenset()


def _asset_desc(asset: dict, assets_map: dict, appid: int) -> dict | None:
    """Resolve an asset to its description entry in the history assets map.

    Steam may key the history assets by the old id (before the purchase), the
    new id (after) or by a different final asset id - so exact id lookups are
    tried first, then a match on ``classid``+``instanceid`` (stable per item).
    """
    try:
        app_map = assets_map.get(str(asset.get("appid")) or appid) or {}
        for ctx_key, aid_key in (
            (asset.get("contextid"), asset.get("id")),
            (asset.get("new_contextid"), asset.get("new_id")),
        ):
            desc = (app_map.get(str(ctx_key)) or {}).get(str(aid_key))
            if desc:
                return desc
        # Fall back to the stable class id (the asset may have a different
        # final id after the purchase was credited).
        cls = str(asset.get("classid"))
        inst = str(asset.get("instanceid"))
        for ctx_map in app_map.values():
            for desc in ctx_map.values():
                if (
                    str(desc.get("classid")) == cls
                    and str(desc.get("instanceid")) == inst
                ):
                    return desc
    except Exception:
        pass
    return None


def _asset_name(asset: dict, assets_map: dict, appid: int) -> str | None:
    """Resolve an asset to its market hash name via the history assets map."""
    desc = _asset_desc(asset, assets_map, appid)
    return (desc or {}).get("market_hash_name") if desc else None


def _marketable_restriction_days(asset: dict, assets_map: dict, appid: int) -> int:
    """Days until the bought item can be re-listed on the market.

    Steam reports this as ``market_marketable_restriction`` on the purchase's
    asset description (0 = sellable immediately). When the field is missing,
    fall back to the conservative 7-day trade ban.
    """
    desc = _asset_desc(asset, assets_map, appid)
    raw = (desc or {}).get("market_marketable_restriction")
    if raw is None:
        return constants.TRADE_BAN_DAYS
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return constants.TRADE_BAN_DAYS


class TradeConfirmService:
    """Matches purchases, manages sell orders and completes deals (Stage 6)."""

    def __init__(self, steam_client: SteamClient, rate_service: RateService):
        self.steam = steam_client
        self.rate_service = rate_service

    async def run(self, game: Game) -> None:
        appid = GAME_APPIDS[game]
        rate = await self.rate_service.get_usd_to_uah_rate()
        history = await self.steam.get_market_history(appid)
        # Our SteamID (parsed from the cookie value before the first `||`).
        our_steamid = (
            settings.steam.login_secure.split("||")[0].split("%7C%7C")[0]
            if settings.steam.login_secure
            else ""
        )
        # Asset ids we already SOLD (per history) - we must not try to place a
        # sell order for them again (Steam would reject "no longer in inventory").
        sold_asset_ids: set[str] = set()
        for d in (history.get("purchases") or {}).values():
            if not isinstance(d, dict):
                continue
            asset = d.get("asset") or {}
            if (
                d.get("steamid_purchaser") != our_steamid
                and asset.get("appid") == appid
                and asset.get("new_id")
            ):
                sold_asset_ids.add(str(asset.get("new_id")))
        ctx = TradeContext(
            game=game,
            appid=appid,
            rate=rate,
            purchases=history.get("purchases") or {},
            assets_map=history.get("assets") or {},
            our_steamid=our_steamid,
            filtered_realistic=await self._load_filtered_realistic(game),
            sold_asset_ids=frozenset(sold_asset_ids),
        )

        matched = await self._match_purchases(ctx)
        await self._manage_sells(ctx)
        sold = await self._detect_sales(ctx)
        logger.info(f"{game.value}: trade confirm matched {matched}, sold {sold}")

    async def _load_filtered_realistic(self, game: Game) -> dict[str, float]:
        """Realistic price map from the current filter (Stage 4)."""
        async with UnitOfWork() as uow:
            return await uow.evaluation.get_realistic_map(game.value)

    # ---- A. match purchases ----

    async def _match_purchases(self, ctx: TradeContext) -> int:
        async with UnitOfWork() as uow:
            seen = await uow.sell_listings.seen_pairs(ctx.game.value)
            # Buy order mirror (one row per active Steam order).
            buy_orders = await uow.buy_orders.get_map(ctx.game.value)

            matched = 0
            for data in ctx.purchases.values():
                if await self._process_purchase(ctx, uow, data, seen, buy_orders):
                    matched += 1
        return matched

    async def _process_purchase(
        self, ctx: TradeContext, uow, data, seen: set, buy_orders: dict
    ) -> bool:
        """Record one of our purchases: fill the order, create the sell
        listing (market hold from Steam) and the deal buy-half. Returns True
        if matched."""
        game, rate = ctx.game, ctx.rate
        if not isinstance(data, dict):
            return False
        if data.get("steamid_purchaser") != ctx.our_steamid:
            return False
        asset = data.get("asset") or {}
        if asset.get("appid") != ctx.appid:
            return False
        name = _asset_name(asset, ctx.assets_map, ctx.appid)
        if not name:
            return False
        asset_id = str(asset.get("new_id") or asset.get("id") or "")
        if (name, asset_id) in seen:
            return False
        # A purchase whose asset was already recorded in deal_history must not
        # be matched again (e.g. on re-runs after the mirror row was deleted) -
        # otherwise a duplicate deal row is created for the same asset.
        if asset_id and await uow.deals.exists_by_asset(asset_id):
            return False

        # Match to OUR buy order. The live mirror row exists only while the
        # order is active; if it was already removed (filled, or canceled with
        # a misleading success=1), fall back to the immutable buy_order_log to
        # recover the buy meta - otherwise the purchase would be skipped.
        order = buy_orders.get(name)
        order_buy_meta = None
        steam_order_id = None
        if order is not None:
            order_buy_meta = order.buy_meta
            steam_order_id = order.steam_buy_order_id
        else:
            order_buy_meta = await uow.buy_order_log.latest_meta_by_name(
                game.value, name, only_open=True
            )
        if order_buy_meta is None and order is None:
            return False  # not one of our orders
        ts = data.get("time_sold") or data.get("time_event") or 0
        bought_at = datetime.fromtimestamp(ts, UTC)

        # Steam reports the item price (paid_amount) plus the buyer fee
        # (paid_fee) in minor units - together they are what we actually paid.
        paid_minor = int(data.get("paid_amount") or 0) + int(data.get("paid_fee") or 0)
        buy_price_usd = round(paid_minor / 100 / rate, 4)
        context_id = str(asset.get("new_contextid") or asset.get("contextid") or "")
        realistic_usd = self._realistic_from_meta(order_buy_meta) or ctx.filtered_realistic.get(name)
        sell_price_usd, est_profit_pct, status = await self._initial_sell_price(
            ctx, name, buy_price_usd, realistic_usd, STATUS_LISTED, order_buy_meta
        )

        # Items bought from the market may be re-listable immediately - Steam
        # reports the remaining market hold (market_marketable_restriction) on
        # the purchase's asset; 0 = sell right away.
        restriction_days = _marketable_restriction_days(asset, ctx.assets_map, ctx.appid)

        if order is not None:
            await uow.buy_orders.delete(order)  # order filled -> mirror cleans up
        else:
            await uow.buy_order_log.mark_filled(
                game.value, name, steam_order_id, bought_at
            )

        uow.sell_listings.add_new(
            game=game.value,
            name=name,
            bought_at=bought_at,
            buy_price_usd=buy_price_usd,
            status=status,
            listed_at=bought_at,
            banned_to=bought_at + timedelta(days=restriction_days),
            asset_id=asset_id,
            context_id=context_id,
            sell_price_usd=sell_price_usd,
            estimated_profit_pct=est_profit_pct,
        )
        uow.deals.add_new(
            game=game.value,
            name=name,
            asset_id=asset_id,
            bought_at=bought_at,
            buy_price_usd=buy_price_usd,
            realistic_sell_price_usd_at_buy_moment=realistic_usd,
            estimated_profit_pct=self._buy_est_profit(realistic_usd, buy_price_usd),
            buy_meta=order_buy_meta,
        )
        seen.add((name, asset_id))
        await _notifier.send(f"🛒 {name}: bought for {buy_price_usd:.2f} USD")
        return True

    @staticmethod
    def _realistic_from_meta(order_buy_meta: dict | None) -> float | None:
        if not order_buy_meta:
            return None
        return (order_buy_meta.get("evaluation") or {}).get("realistic_sell_price")

    async def _initial_sell_price(
        self,
        ctx: TradeContext,
        name: str,
        buy_price_usd: float,
        realistic_usd: float | None,
        status: str,
        order_buy_meta: dict | None,
    ) -> tuple[float | None, float | None, str]:
        """Estimate the initial sell price from the order book (or the order's meta)."""
        try:
            ob = (order_buy_meta or {}).get("order_book_snapshot") or {}
            if not ob:
                ob = await self.steam.get_order_book(ctx.appid, name)
            levels = sell_ladder_from_order_book(ob)
            sell_uah = compute_sell_price_uah(
                buy_price_usd * ctx.rate,
                levels,
                realistic_price_uah=(realistic_usd * ctx.rate if realistic_usd else None),
            )
            if sell_uah is not None:
                pnl = profit_loss_pct(buy_price_usd * ctx.rate, sell_uah)
                if pnl is not None and pnl <= -constants.MAX_LOSS_PCT:
                    return None, None, STATUS_MANUAL  # losing >10% - manual sale
                return round(sell_uah / ctx.rate, 4), round(pnl, 2), status
        except Exception as e:
            logger.warning(f"sell price for {name} failed: {e}")
        return None, None, status

    @staticmethod
    def _buy_est_profit(realistic_usd: float | None, buy_price_usd: float) -> float | None:
        """Estimated profit % at buy time (net of the sell fee)."""
        if not realistic_usd or not buy_price_usd:
            return None
        return round(
            (realistic_usd * (1 - constants.SELL_FEE_RATE) - buy_price_usd)
            / buy_price_usd
            * 100,
            2,
        )

    # ---- B. manage sells ----

    async def _manage_sells(self, ctx: TradeContext) -> None:
        game = ctx.game
        now = now_utc()
        async with UnitOfWork() as uow:
            listings = await uow.sell_listings.get_managed(
                game.value, [STATUS_LISTED, STATUS_MANUAL], before=now
            )
            # Realistic at buy time (fallback when the item left the filter) and
            # the open deals keyed by (name, asset_id) so the sell decision meta
            # lands on the deal_history row directly.
            open_deals = {
                (r.market_hash_name, r.asset_id): r
                for r in await uow.deals.open_by_game(game.value)
            }
            realistic_by_name = {
                r.market_hash_name: r.realistic_sell_price_usd_at_buy_moment
                for r in open_deals.values()
            }
            # Max weekly price (no spikes), USD - the primary sell ask.
            week_price_by_name = {}
            for listing in listings:
                if listing.status == STATUS_MANUAL:
                    continue
                days = await uow.price_history.last_days(
                    game.value, listing.market_hash_name, 7
                )
                week = weekly_max_price([p for _, p in days])
                if week is not None:
                    week_price_by_name[listing.market_hash_name] = week

            for listing in listings:
                if listing.status == STATUS_MANUAL:
                    await self._cancel_manual_listing(listing)
                    continue
                await self._manage_listed(
                    ctx, listing, open_deals, realistic_by_name, week_price_by_name
                )

            await self._reconcile_with_steam(uow, game)

    async def _cancel_manual_listing(self, listing) -> None:
        """Bot never touches MANUAL items - only remove a sell listing once."""
        if listing.steam_listing_id:
            try:
                await self.steam.cancel_sell_order(listing.steam_listing_id)
                listing.steam_listing_id = None
            except Exception as e:
                logger.warning(f"cancel sell {listing.steam_listing_id} failed: {e}")

    async def _manage_listed(
        self,
        ctx: TradeContext,
        listing,
        open_deals: dict[tuple[str, str], object],
        realistic_by_name: dict[str, float],
        week_price_by_name: dict[str, float],
    ) -> None:
        """LISTED past the ban: recompute the ask and (re)place the sell order."""
        if not listing.asset_id or not listing.context_id:
            return
        # Already sold (history shows this asset was sold) - do not try to
        # place a sell order; Part C finalizes the sale from history.
        if listing.asset_id in ctx.sold_asset_ids:
            logger.info(
                f"{ctx.game.value} {listing.market_hash_name}: asset already sold, "
                f"skipping re-list (will finalize from history)"
            )
            return
        try:
            ob = await self.steam.get_order_book(ctx.appid, listing.market_hash_name)
            levels = sell_ladder_from_order_book(ob)
            # Prefer the CURRENT realistic (stage 4) if the item is still in
            # the filter; fall back to the buy-time realistic.
            cur_realistic = ctx.filtered_realistic.get(listing.market_hash_name)
            realistic_usd = (
                cur_realistic
                if cur_realistic is not None
                else realistic_by_name.get(listing.market_hash_name)
            )
            realistic_uah = (realistic_usd or 0) * ctx.rate
            week_usd = week_price_by_name.get(listing.market_hash_name)
            week_uah = week_usd * ctx.rate if week_usd is not None else None
            # Ask selection: week max if above realistic and below min_sell,
            # else min_sell - 1. Returns None when it cannot be sold (no weekly
            # price, or the weekly max does not beat the realistic price).
            sell_uah = compute_sell_price_uah(
                listing.buy_price_usd * ctx.rate,
                levels,
                realistic_uah,
                week_price_uah=week_uah,
            )
            if sell_uah is None:
                pnl = profit_loss_pct(
                    listing.buy_price_usd * ctx.rate, realistic_uah or 0
                )
                await self._transition_to_manual(listing, pnl)
                logger.info(
                    f"{ctx.game.value} {listing.market_hash_name}: no sellable price "
                    f"(weekly max {week_uah if week_uah is not None else 'n/a'}, "
                    f"realistic {realistic_uah:.2f} UAH) -> MANUAL"
                )
                return
            pnl = profit_loss_pct(listing.buy_price_usd * ctx.rate, sell_uah)
            if pnl is not None and pnl <= -constants.MAX_LOSS_PCT:
                await self._transition_to_manual(listing, pnl)
                return
            deal = open_deals.get((listing.market_hash_name, listing.asset_id))
            await self._place_or_update_sell(ctx, listing, deal, ob, sell_uah, pnl, realistic_usd)
        except Exception as e:
            logger.warning(f"sell order for {listing.market_hash_name} failed: {e}")

    async def _transition_to_manual(self, listing, pnl) -> None:
        """Transition to MANUAL: remove the sell order once."""
        listing.status = STATUS_MANUAL
        listing.sell_price_usd = None
        listing.estimated_profit_pct = round(pnl, 2)
        if listing.steam_listing_id:
            await self._cancel_manual_listing(listing)
        await _notifier.send(
            f"⚠️ {listing.market_hash_name} -> MANUAL (loss {pnl:.1f}%), sell by hand"
        )

    async def _place_or_update_sell(
        self, ctx, listing, deal, ob, sell_uah, pnl, realistic_usd
    ) -> None:
        """Place a sell order, avoiding duplicates on re-runs (same price -> skip).

        Steam's ``/sellitem/`` ``price`` field is the NET amount the seller
        receives and adds the market fee on top for the buyer, so the buyer's
        price ends up ``sell_uah`` only if we submit ``sell_uah / (1 + fee)``.

        The sell decision meta is written to the open ``deal_history`` row
        directly (the listing mirror does not keep it).
        """
        if listing.steam_listing_id:
            if listing.sell_price_usd and abs(sell_uah / ctx.rate - listing.sell_price_usd) < 0.01:
                return
            await self._cancel_manual_listing(listing)
        net_uah = sell_uah / (1 + constants.SELL_FEE_RATE)
        resp = await self.steam.place_sell_order(
            ctx.appid, listing.context_id, listing.asset_id, uah_to_minor(net_uah)
        )
        if resp.get("success") == 1:
            listing.steam_listing_id = str(resp.get("listingid") or resp.get("id") or "")
            listing.sell_price_usd = round(sell_uah / ctx.rate, 4)
            listing.estimated_profit_pct = round(pnl, 2) if pnl is not None else None
            # Sell decision meta: order book at placement + level.
            if deal is not None:
                deal.sell_meta = {
                    "order_book_snapshot": ob,
                    "sell_uah": sell_uah,
                    "realistic_usd": realistic_usd,
                }
            logger.info(
                f"{ctx.game.value} {listing.market_hash_name}: sell order placed at "
                f"{sell_uah:.2f} UAH (net {net_uah:.2f} UAH)"
            )
        else:
            logger.warning(f"{ctx.game.value} {listing.market_hash_name}: sell rejected: {resp}")

    async def _reconcile_with_steam(self, uow, game) -> None:
        """A LISTED row whose listing is gone on Steam (filled/removed) keeps its
        row - we still own the item - but its id/price are cleared so the next
        run re-lists it. Fills are finalized by Part C from history."""
        try:
            steam_listings = await self.steam.get_my_sell_listings()
            active_ids = {
                str(lst.get("listingid") or lst.get("id") or "") for lst in steam_listings
            }
        except Exception as e:
            logger.warning(f"get_my_sell_listings failed: {e}")
            return
        for listing in await uow.sell_listings.get_managed(game.value, [STATUS_LISTED]):
            if listing.steam_listing_id and listing.steam_listing_id not in active_ids:
                listing.steam_listing_id = None
                listing.sell_price_usd = None
                logger.info(
                    f"{game.value} {listing.market_hash_name}: sell listing no longer "
                    f"active on Steam, will re-list"
                )

    # ---- C. detect sales ----

    async def _detect_sales(self, ctx: TradeContext) -> int:
        game = ctx.game
        async with UnitOfWork() as uow:
            active_rows = await uow.sell_listings.get_active_sorted(
                game.value, [STATUS_LISTED, STATUS_MANUAL]
            )
            sold_map: dict[str, list[MySellListing]] = {}
            for row in active_rows:
                sold_map.setdefault(row.market_hash_name, []).append(row)

            open_deals = {
                (r.market_hash_name, r.asset_id): r
                for r in await uow.deals.open_by_game(game.value)
            }

            sold = 0
            for data in ctx.purchases.values():
                if await self._complete_sale(ctx, uow, data, sold_map, open_deals):
                    sold += 1

            if sold:
                logger.info(f"{game.value}: {sold} items sold, deals completed")
            return sold

    async def _complete_sale(
        self, ctx: TradeContext, uow, data, sold_map: dict, open_deals: dict
    ) -> bool:
        """Finalize one sale: complete the deal, drop the mirror row."""
        game, rate = ctx.game, ctx.rate
        if not isinstance(data, dict):
            return False
        if data.get("steamid_purchaser") == ctx.our_steamid:
            return False  # this is us buying, not selling
        asset = data.get("asset") or {}
        if asset.get("appid") != ctx.appid:
            return False
        name = _asset_name(asset, ctx.assets_map, ctx.appid)
        if not name or name not in sold_map:
            return False
        row = sold_map[name][0]
        asset_id = str(asset.get("new_id") or asset.get("id") or "")
        ts = data.get("time_sold") or data.get("time_event") or 0
        sold_price_usd = round(int(data.get("received_amount") or 0) / 100 / rate, 4)
        pnl_usd, pnl_pct = self._pnl(row.buy_price_usd, sold_price_usd)

        # Complete the matching open deal.
        deal = open_deals.get((name, asset_id))
        if deal is None and row.bought_at:
            deal = next(
                (
                    d
                    for (n, _), d in open_deals.items()
                    if n == name and d.bought_at == row.bought_at
                ),
                None,
            )
        if deal is not None:
            deal.sold_at = datetime.fromtimestamp(ts, UTC)
            deal.sell_price_usd = sold_price_usd
            deal.real_profit_usd = pnl_usd
            deal.real_profit_pct = pnl_pct

        # The mirror row goes away - the deal lives in deal_history.
        await uow.sell_listings.delete(row)
        sold_map[name].pop(0)
        logger.info(f"{game.value} {name}: SOLD at {sold_price_usd} USD (pnl {pnl_pct}%)")
        await _notifier.send(f"💰 {name}: {pnl_usd:+.2f} USD ({pnl_pct:+.1f}%)")
        return True

    @staticmethod
    def _pnl(buy_price_usd: float | None, sold_price_usd: float) -> tuple[float | None, float | None]:
        if not buy_price_usd:
            return None, None
        pnl_usd = round(sold_price_usd - buy_price_usd, 4)
        pnl_pct = round((sold_price_usd - buy_price_usd) / buy_price_usd * 100, 2)
        return pnl_usd, pnl_pct
