"""MarketDB item DTO."""

from pydantic import BaseModel


class MarketdbItemDTO(BaseModel):
    """One MarketDB price row (USD)."""

    market_hash_name: str
    game: str
    run_log_id: int
    sales: int
    sales_720h: int
    median_price: float
    last_price: float | None = None
