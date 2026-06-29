import logging
import httpx

logger = logging.getLogger(__name__)

META_WHATSAPP_API_URL = "https://graph.facebook.com/v19.0"


class WhatsAppClient:
    """
    Async client for Meta WhatsApp Business Cloud API.
    Docs: https://developers.facebook.com/docs/whatsapp/cloud-api/messages/
    
    Supports both text messages (for testing/simple use) and HSM templates
    (for production compliance). Gracefully no-ops when credentials are not configured.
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
        Send a text WhatsApp message (for testing only).
        
        WARNING: Meta's WhatsApp API only allows text messages within a 24-hour
        window after the user initiates contact. For day-3+ follow-ups, use
        send_template() with an approved HSM template instead.
        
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

        try:
            response = await self._http.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

            message_id = data.get("messages", [{}])[0].get("id") or None
            logger.info(f"WhatsApp text sent to {to_phone}: msg_id={message_id}")
            return message_id
        except Exception as e:
            logger.error(f"WhatsApp text send failed: {e}")
            raise

    async def send_template(
        self,
        to_phone: str,
        template_name: str,
        language_code: str = "en",
        parameters: list | None = None,
    ) -> str | None:
        """
        Send an HSM (pre-approved template) WhatsApp message.
        
        This is the production-compliant way to send messages outside the 24-hour
        window. Templates must be pre-approved by Meta in the WhatsApp Business Account.
        
        Args:
            to_phone: Recipient phone number (E.164 format or raw)
            template_name: Name of the approved template (e.g., "lead_followup_ru")
            language_code: Template language code (e.g., "ru" for Russian)
            parameters: List of parameter values to substitute in the template
                       Example: [{"type": "text", "text": "John"}] for {{1}}
        
        Returns message ID (wamid.*) or None if not configured.
        
        Raises: httpx.HTTPStatusError if the template request fails.
        """
        if not self._token or not self._phone_id:
            logger.debug("WhatsApp not configured, skipping template send")
            return None

        phone = to_phone.lstrip("+")

        url = f"{META_WHATSAPP_API_URL}/{self._phone_id}/messages"
        
        # Build the template component with parameters
        template_component = {
            "type": "body",
        }
        if parameters:
            template_component["parameters"] = parameters

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {
                    "code": language_code,
                },
                "components": [template_component] if parameters else [],
            },
        }

        try:
            response = await self._http.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

            message_id = data.get("messages", [{}])[0].get("id") or None
            logger.info(
                f"WhatsApp HSM template '{template_name}' sent to {to_phone}: msg_id={message_id}"
            )
            return message_id
        except Exception as e:
            logger.error(f"WhatsApp template send failed ({template_name}): {e}")
            raise

    async def close(self) -> None:
        await self._http.aclose()
