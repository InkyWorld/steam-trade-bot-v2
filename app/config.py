"""Application configuration (grouped nested models)."""

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class MarketdbSettings(BaseModel):
    base_url: str = "https://www.marketdb.info/api/v1"


class Stage1Settings(BaseModel):
    """MarketDB pre-filter (per game)."""

    min_sales_per_week: int = 20
    min_sales_month: int = 80
    min_price_usd: float = 0.5
    max_price_usd: float = 5.0
    steam_search_rate_per_sec: float = 10.0


class Stage2Settings(BaseModel):
    """Order book collection."""

    rate_per_sec: float = 25.0
    concurrency: int = 5


class Stage3Settings(BaseModel):
    """Price history collection."""

    rate_per_sec: float = 25.0


class TradeSettings(BaseModel):
    """Profit thresholds."""

    min_profit_pct: float = 10.0
    max_profit_pct: float = 100.0


class SteamSettings(BaseModel):
    """Steam session cookies (price history, buy/sell orders)."""

    login_secure: str | None = None
    sessionid: str | None = None
    browserid: str | None = None
    country: str | None = None
    timezone_offset: str | None = None
    language: str | None = None
    web_trade_eligibility: str | None = None
    timezone_name: str | None = None
    currency_code: int = 18


class TelegramSettings(BaseModel):
    """Telegram notifications (empty = disabled)."""

    bot_token: str | None = None
    chat_id: str | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    database_url: str = "sqlite+aiosqlite:///data/bot.db"

    marketdb: MarketdbSettings = MarketdbSettings()
    stage1: Stage1Settings = Stage1Settings()
    stage2: Stage2Settings = Stage2Settings()
    stage3: Stage3Settings = Stage3Settings()
    trade: TradeSettings = TradeSettings()
    steam: SteamSettings = SteamSettings()
    telegram: TelegramSettings = TelegramSettings()

    # Per-stage log files are written here (must be a local bind mount).
    logs_dir: str = "logs"


settings = Settings()
