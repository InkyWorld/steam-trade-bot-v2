"""USD -> UAH exchange rate from MarketDB."""

import logging

from app.clients.marketdb_client import MarketdbClient

logger = logging.getLogger(__name__)


class RateService:
    """Provide the USD -> UAH exchange rate from MarketDB."""

    def __init__(self, marketdb: MarketdbClient):
        self.marketdb = marketdb

    async def get_usd_to_uah_rate(self) -> float:
        """Return UAH per 1 USD, or ``None`` when unavailable."""
        rate = await self.marketdb.get_exchange_rate("UAH")
        if rate is None:
            logger.warning("USD/UAH rate unavailable from MarketDB")
            raise ValueError("USD/UAH rate unavailable from MarketDB")
        if rate is not None:
            logger.info(f"Rate from MarketDB: {rate}")
        return rate
