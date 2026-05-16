import logging
import httpx

logger = logging.getLogger(__name__)

CALL_STATUS_ANSWERED = "200"
CALL_STATUS_NO_ANSWER = "304"
CALL_STATUS_BUSY = "486"
CALL_STATUS_FAILED = "603"


class BitrixClient:
    """
    Async HTTP client for Bitrix24 REST API.
    Uses incoming webhook authentication.
    """

    def __init__(self, webhook_url: str):
        self._webhook_url = webhook_url.rstrip("/") + "/"
        self._http = httpx.AsyncClient(timeout=10.0)

    async def call_api(self, method: str, params: dict) -> dict:
        """Call a Bitrix24 REST API method. Returns the 'result' field."""
        url = f"{self._webhook_url}{method}"
        response = await self._http.post(url, json=params)
        response.raise_for_status()
        data = response.json()
        logger.debug(f"Bitrix API {method}: {data}")
        return data.get("result", data)

    async def register_call(
        self,
        user_id: str,
        phone: str,
        crm_entity_id: str,
        crm_entity_type: str = "LEAD",
    ) -> str:
        """Register outbound call. Returns Bitrix24 CALL_ID."""
        result = await self.call_api("telephony.externalcall.register", {
            "USER_ID": user_id,
            "PHONE_NUMBER": phone,
            "TYPE": 1,
            "CRM_ENTITY_TYPE": crm_entity_type,
            "CRM_ENTITY_ID": crm_entity_id,
            "SHOW": 1,
        })
        call_id = result.get("CALL_ID", "")
        logger.info(f"Bitrix call registered: {call_id} for {crm_entity_type}/{crm_entity_id}")
        return call_id

    async def finish_call(
        self,
        call_id: str,
        user_id: str,
        duration: int,
        status_code: str = CALL_STATUS_ANSWERED,
    ) -> dict:
        """Mark call as finished in Bitrix24."""
        result = await self.call_api("telephony.externalcall.finish", {
            "CALL_ID": call_id,
            "USER_ID": user_id,
            "DURATION": duration,
            "STATUS_CODE": status_code,
        })
        logger.info(f"Bitrix call finished: {call_id}, duration={duration}s")
        return result

    async def attach_recording(self, call_id: str, recording_url: str) -> dict:
        """Attach recording URL to a Bitrix24 call."""
        result = await self.call_api("telephony.externalcall.attachrecord", {
            "CALL_ID": call_id,
            "RECORD_URL": recording_url,
        })
        logger.info(f"Bitrix recording attached to call {call_id}")
        return result

    async def update_lead(self, bitrix_id: str, fields: dict) -> bool:
        """Update CRM Lead fields."""
        result = await self.call_api("crm.lead.update", {
            "ID": bitrix_id,
            "FIELDS": fields,
        })
        logger.info(f"Bitrix lead {bitrix_id} updated")
        return bool(result)

    async def create_lead(self, fields: dict) -> str:
        """Create CRM Lead. Returns new lead ID as string."""
        result = await self.call_api("crm.lead.add", {"FIELDS": fields})
        bitrix_id = str(result)
        logger.info(f"Bitrix lead created: id={bitrix_id}")
        return bitrix_id

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._http.aclose()
