# Steam Market Trade Bot

An automated bot for the Steam Community Market that finds underpriced items
across several games, places buy orders, and manages the sell side — all
through Steam's own web endpoints (no WebSocket, no private API).

## How it works

The bot runs a 6-stage pipeline per game:

| # | Stage | What it does |
|---|-------|--------------|
| 1 | **Items** | Collects the tradable item universe (MarketDB weekly/monthly prices, or Steam market search) and pre-filters by sales / price band. |
| 2 | **Order books** | Fetches the live buy/sell ladder for each filtered item. |
| 3 | **Price history** | Downloads the last 90 days of daily prices (Steam cookie required). |
| 4 | **Evaluate** | Computes a *realistic* sell price and keeps only items that clear the minimum profit threshold. |
| 5 | **Buy orders** | Places buy orders at `best buy + 0.01`, keeping the mirror in sync. |
| 6 | **Trade confirm** | Matches filled buy orders, manages sell listings, and completes deals. |

Stages 1-4 collect data; stages 5-6 place **real** orders on Steam.

### The realistic price

The *realistic* sell price is the price an item can realistically be sold at,
derived from its recent history. It is the median of a 14-day window with a
set of guards: fresh up-spikes, bimodal (two-cluster) distributions, spikes
that have passed or faded, stale values, steep-fall forecasts, and a manual
fallback. A final correction pass compares the last-3/7/30/90-day levels to
the 90-day baseline and adjusts or marks the item `MANUAL`.

All algorithm thresholds live in `app/constants.py`, not in env settings.

### Trading

- **Buy** bid = current highest buy order + `0.01` (the minimum Steam tick),
  only when it stays within the filtered profit range.
- **Sell** ask = the week's max price (excluding sharp spikes) when it beats
  the realistic price and the current cheapest seller, otherwise
  `min_sell - 1`.
- Items that would lose more than `10%` are flagged `MANUAL` (the bot never
  force-sells them).

Every buy order is also recorded in an immutable `buy_order_log` so the
placement-time decision meta survives the live mirror being deleted when the
order fills.

## Requirements

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- A Steam account with the `steamLoginSecure` and `sessionid` cookies
  (DevTools → Application → Cookies → steamcommunity.com)
- A [MarketDB](https://www.marketdb.info) API key (base URL)

## Setup

```bash
# 1. Copy the env template and fill in your values
cp env.example .env

# 2. Install dependencies
uv sync

# 3. Run a full collection and trade cycle
uv run python -m app run 1-6
```

The first run applies the Alembic migrations and creates the SQLite database
at `data/bot.db` (git-ignored).

## Usage

```bash
# Run specific stages (supports 1-4, 1-6, 3,5, etc.)
uv run python -m app run 1-6
uv run python -m app run 5

# Open FilteredByEvaluationCriteria in Firefox and print a price table
uv run python -m app open_eval

# Show / cancel active Steam buy orders
uv run python -m app orders
uv run python -m app cancel <order_id>
```

The same commands are available through the `Makefile`:

```bash
make run STAGES=1-6
make open_eval
make orders
```

## Configuration

Copy `env.example` to `.env`. Key settings:

| Variable | Purpose |
|----------|---------|
| `DATABASE_URL` | SQLite file path (default `data/bot.db`) |
| `STAGE2__RATE_PER_SEC` / `STAGE2__CONCURRENCY` | Order-book request rate and parallelism |
| `STAGE3__RATE_PER_SEC` | Price-history request rate |
| `STEAM__LOGIN_SECURE` | Required for price history and trading |
| `STEAM__SESSIONID` | Required for placing/canceling orders |
| `TRADE__MIN_PROFIT_PCT` | Minimum profit to keep an item (default 10) |
| `TELEGRAM__BOT_TOKEN` / `TELEGRAM__CHAT_ID` | Optional notifications |

## Data model

Ownership and deals are tracked separately:

- `my_buy_orders` — **live mirror** of active Steam buy orders (deleted when an
  order fills or is canceled).
- `buy_order_log` — **immutable log** of every placement, keeping the buy meta.
- `my_sell_listings` — items we own that are listed or waiting for sale.
- `deal_history` — a complete buy + sell record per item, with final profit.

## Notes

- Prices are stored in USD; the USD/UAH rate is fetched from MarketDB and
  cached. All displayed prices in `open_eval` are converted to UAH.
- Price history is capped at 90 days (all the realistic algorithm needs).
- Steam rate-limits aggressively — the client uses per-endpoint rate limiters,
  exponential backoff on 429s, and a circuit breaker.
