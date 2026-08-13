"""Telegram notifications for critical and trade events.

Disabled when ``telegram_bot_token``/``telegram_chat_id`` are not set.
"""

import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class NotificationService:
    """Sends plain-text messages to a Telegram chat via the Bot API."""

    def __init__(self) -> None:
        self.enabled = bool(settings.telegram.bot_token and settings.telegram.chat_id)
        self._client: httpx.AsyncClient | None = None

    async def _session(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def send(self, message: str) -> None:
        """Send a message; never raises (logging-only on failure)."""
        if not self.enabled:
            return
        try:
            client = await self._session()
            resp = await client.post(
                f"https://api.telegram.org/bot{settings.telegram.bot_token}/sendMessage",
                json={"chat_id": settings.telegram.chat_id, "text": message},
            )
            if resp.status_code != 200:
                logger.warning(f"telegram send failed: {resp.status_code} {resp.text[:200]}")
        except Exception as e:
            logger.warning(f"telegram send failed: {e}")
