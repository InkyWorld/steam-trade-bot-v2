"""Entry point: `python -m app`.

Commands:
    python -m app run 1-4      run the pipeline stages (e.g. 1-3, 1-6, 5, 1)
    python -m app open_eval    open FilteredByEvaluationCriteria in Firefox and
                               print realistic/buy/sell prices + profit (UAH)
    python -m app orders       show my active Steam buy orders
    python -m app cancel ID    cancel a Steam buy order

Stage order: 1 -> 2 -> 3 -> 4 -> 5 -> 6. Stages 5-6 place REAL orders on Steam.
"""

import asyncio
import contextlib
import signal
import subprocess
import sys
from urllib.parse import quote

import typer

from app.clients.marketdb_client import MarketdbClient
from app.clients.rate_limiter import RateLimiter
from app.clients.steam_client import SteamClient
from app.db import engine, init_db
from app.enums import GAME_APPIDS, Game, Stage
from app.logging_setup import setup_logging
from app.pipeline import Pipeline
from app.services.rate_service import RateService

cli = typer.Typer(name="steam-bot", help="Steam market trade bot")

#: USD/UAH rate used for display; refreshed from MarketDB.
FEE_RATE = 0.15


def _parse_stages(spec: str) -> set[Stage]:
    """Parse a stage spec like ``1-4``, ``3,5`` or ``5`` into Stage members."""
    order = list(Stage)
    result: set[Stage] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            for n in range(int(start), int(end) + 1):
                if 1 <= n <= len(order):
                    result.add(order[n - 1])
        else:
            n = int(part)
            if 1 <= n <= len(order):
                result.add(order[n - 1])
    return result


async def _refresh_rate() -> float:
    """Fetch the current USD/UAH rate from MarketDB."""
    marketdb = MarketdbClient()
    try:
        rate = await RateService(marketdb).get_usd_to_uah_rate()
        return rate
    finally:
        await marketdb.close()


async def _cmd_run(stages: set[Stage]) -> None:
    await init_db()
    stop_event = asyncio.Event()

    def _request_stop(signum, frame) -> None:
        stop_event.set()

    # Graceful Ctrl+C: set a stop flag instead of cancelling the task mid-rollback,
    # so aiosqlite does not spew a CancelledError traceback on shutdown.
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, _request_stop)
    try:
        await Pipeline().run(stages, stop_event=stop_event)
    finally:
        signal.signal(signal.SIGINT, previous)
    if stop_event.is_set():
        print("\nPipeline stopped by user (Ctrl+C).")
        raise SystemExit(130)


async def _cmd_open_eval() -> None:
    """Open FilteredByEvaluationCriteria in Firefox and print a price table."""
    # Restore UTF-8 stdout (setup_logging may switch the console encoding).
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")
    await init_db()
    rate = await _refresh_rate()

    firefox = r"C:\Program Files\Mozilla Firefox\firefox.exe"
    async with engine.connect() as c:
        from sqlalchemy import text

        rows = (await c.execute(text(
            "SELECT market_hash_name, game, buy_price, realistic_sell_price, "
            "sell_order_price, profit_pct FROM filtered_by_evaluation_criteria "
            "ORDER BY realistic_sell_price DESC"
        ))).fetchall()

    urls = []
    for name, game, _buy, _real, _sell, _profit in rows:
        appid = GAME_APPIDS[Game(game)]
        urls.append(f"https://steamcommunity.com/market/listings/{appid}/{quote(name, safe='')}")

    if urls:
        subprocess.Popen([firefox, "--new-window", urls[0]] + urls[1:])

    print(f"{'#':>2} {'Реалистик грн':>12} {'Бай грн':>9} {'Селл грн':>9} {'Приб% (нетто)':>12}  Предмет")
    print("-" * 100)
    for i, (name, game, buy, real, sell, _profit) in enumerate(rows, 1):
        real_grn = float(real) * rate
        buy_grn = float(buy) * rate if buy else 0.0
        sell_grn = float(sell) * rate if sell else 0.0
        # Profit considering the sell fee (net).
        net_profit = None
        if buy and real:
            net_profit = (float(real) * (1 - FEE_RATE) - float(buy)) / float(buy) * 100
        profit_str = f"{net_profit:.1f}%" if net_profit is not None else "—"
        print(f"{i:>2} {real_grn:>12.2f} {buy_grn:>9.2f} {sell_grn:>9.2f} {profit_str:>12}  {name} [{game}]")
    print(f"\nВсего: {len(rows)} предметов")


async def _cmd_orders() -> None:
    steam = SteamClient(RateLimiter(4.0))
    orders = await steam.get_my_buy_orders()
    if not orders:
        print("No active buy orders.")
        return
    for o in orders:
        appid = o.get("appid")
        game_name = next((g.value for g, a in GAME_APPIDS.items() if a == appid), str(appid))
        print(f"{o.get('buy_orderid')}  {game_name}  {o.get('hash_name')}  {(int(o.get('price') or 0))/100:.2f} UAH")


async def _cmd_cancel(order_id: str) -> None:
    steam = SteamClient(RateLimiter(4.0))
    result = await steam.cancel_buy_order(order_id)
    print(f"Cancel {order_id}: {result}")


@cli.command()
def run(stages: str = typer.Argument(..., help="Stages to run, e.g. 1-4, 1-6, 5, 1")) -> None:
    setup_logging()
    asyncio.run(_cmd_run(_parse_stages(stages)))


@cli.command("open_eval")
def open_eval() -> None:
    setup_logging()
    asyncio.run(_cmd_open_eval())


@cli.command("orders")
def show_orders() -> None:
    setup_logging()
    asyncio.run(_cmd_orders())


@cli.command()
def cancel(order_id: str = typer.Argument(help="Steam buy order id")) -> None:
    setup_logging()
    asyncio.run(_cmd_cancel(order_id))


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
