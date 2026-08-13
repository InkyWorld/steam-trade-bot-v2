"""Domain enums."""

from enum import StrEnum


class Game(StrEnum):
    """Supported games. The value is the human-readable name stored in the DB."""

    RUST = "Rust"
    CS2 = "CS2"
    TF2 = "TF2"
    DOTA2 = "Dota 2"
    DST = "DST"
    PAYDAY2 = "Payday 2"
    PUBG = "PUBG"


#: MarketDB ``game`` parameter is the Steam App ID.
GAME_APPIDS: dict[Game, int] = {
    Game.RUST: 252490,
    Game.CS2: 730,
    Game.TF2: 440,
    Game.DOTA2: 570,
    Game.DST: 322330,
    Game.PAYDAY2: 218620,
    Game.PUBG: 578080,
}

#: App IDs with a MarketDB price sheet; other games use the Steam market
#: search render as the Stage 1 source.
MARKETDB_SUPPORTED_APPIDS: set[int] = {252490, 440, 570, 730}


class StageStatus(StrEnum):
    """Outcome of a collector stage run."""

    RUNNING = "RUNNING"
    SUCCESSFUL = "SUCCESSFUL"
    FAILED = "FAILED"


class ListingStatus(StrEnum):
    """Sell-listing statuses (stored as the string value in my_sell_listings)."""

    LISTED = "LISTED"
    MANUAL = "MANUAL"
    SOLD = "SOLD"


class Stage(StrEnum):
    """Pipeline stages; declaration order = stage number and execution order (1..6)."""

    MARKETDB_ITEMS = "marketdb_items"      # 1 - collect items (source)
    ORDER_BOOKS = "order_books"            # 2 - order book snapshots
    PRICE_HISTORY = "price_history"        # 3 - price history
    EVALUATE = "evaluate"                  # 4 - realistic + corrections -> filtered list
    BUY_ORDERS = "buy_orders"              # 5 - place Steam buy orders
    TRADE_CONFIRM = "trade_confirm"        # 6 - match purchases, manage sells, complete deals
