import logging
import httpx

logger = logging.getLogger(__name__)

META_WHATSAPP_API_URL = "https://graph.facebook.com/v19.0"


class WhatsAppClient:
    """
    Async client for Meta WhatsApp Business Cloud API.
    Docs: https://developers.facebook.com/docs/whatsapp/cloud-api/messages/text-messages
    Gracefully no-ops when credentials are not configured.
    """

    def __init__(self, token: str, phone_id: str, from_number: str):
        self._token = token
        self._phone_id = phone_id
        self._from_number = from_number
        self._http = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=10.0,
        )

    async def send_message(self, to_phone: str, text: str) -> str | None:
        """
        Send a text WhatsApp message.
        Returns message ID (wamid.*) or None if not configured.
        """
        if not self._token or not self._phone_id:
            logger.debug("WhatsApp not configured, skipping send")
            return None

        # Meta requires E.164 without leading +
        phone = to_phone.lstrip("+")

        url = f"{META_WHATSAPP_API_URL}/{self._phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "text",
            "text": {"preview_url": False, "body": text},
        }

        response = await self._http.post(url, json=payload)
        response.raise_for_status()
        data = response.json()

        message_id = data.get("messages", [{}])[0].get("id") or None
        logger.info(f"WhatsApp sent to {to_phone}: msg_id={message_id}")
        return message_id

    async def close(self) -> None:
        await self._http.aclose()
