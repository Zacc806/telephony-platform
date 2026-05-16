import logging
import httpx

logger = logging.getLogger(__name__)

TELEGRAM_API_URL = "https://api.telegram.org"


class TelegramClient:
    """
    Async client for Telegram Bot API.
    Docs: https://core.telegram.org/bots/api#sendmessage
    Gracefully no-ops when credentials are not configured.
    """

    def __init__(self, bot_token: str, chat_id: str):
        self._bot_token = bot_token
        self._chat_id = chat_id
        self._http = httpx.AsyncClient(timeout=10.0)

    async def send_alert(self, text: str, parse_mode: str = "HTML") -> dict | None:
        """
        Send alert message to supervisor chat.
        Returns Telegram result dict or None if not configured.
        """
        if not self._bot_token or not self._chat_id:
            logger.debug("Telegram not configured, skipping alert")
            return None

        url = f"{TELEGRAM_API_URL}/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }

        response = await self._http.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
        logger.info(f"Telegram alert sent: {text[:50]}...")
        return data.get("result")

    async def close(self) -> None:
        await self._http.aclose()
