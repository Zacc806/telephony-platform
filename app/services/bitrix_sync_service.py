import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.bitrix import (
    BitrixClient,
    CALL_STATUS_ANSWERED,
    CALL_STATUS_NO_ANSWER,
    CALL_STATUS_BUSY,
    CALL_STATUS_FAILED,
)
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult

logger = logging.getLogger(__name__)

RESULT_TO_BITRIX_STATUS = {
    CallResult.ANSWERED: CALL_STATUS_ANSWERED,
    CallResult.NO_ANSWER: CALL_STATUS_NO_ANSWER,
    CallResult.BUSY: CALL_STATUS_BUSY,
    CallResult.FAILED: CALL_STATUS_FAILED,
    CallResult.DROPPED: CALL_STATUS_NO_ANSWER,
}

STATUS_TO_BITRIX = {
    LeadStatus.NEW: "NEW",
    LeadStatus.IN_PROGRESS: "IN_PROCESS",
    LeadStatus.ANSWERED: "IN_PROCESS",
    LeadStatus.MEETING: "CONVERTED",
    LeadStatus.REJECTED: "JUNK",
    LeadStatus.UNAVAILABLE: "JUNK",
    LeadStatus.MESSENGER: "IN_PROCESS",
    LeadStatus.SCHEDULED: "IN_PROCESS",
}


class BitrixSyncService:
    def __init__(self, db: AsyncSession, bitrix: BitrixClient, user_id: str):
        self._db = db
        self._bitrix = bitrix
        self._user_id = user_id

    async def sync_call_start(self, lead: Lead, manager_extension: str) -> str | None:
        """Register outbound call start in Bitrix24. Returns CALL_ID or None."""
        if not lead.bitrix_id:
            logger.debug(f"sync_call_start: lead {lead.id} has no bitrix_id, skipping")
            return None
        bitrix_call_id = await self._bitrix.register_call(
            user_id=self._user_id,
            phone=lead.phone,
            crm_entity_id=lead.bitrix_id,
        )
        return bitrix_call_id

    async def sync_call_finish(
        self,
        bitrix_call_id: str,
        call: Call,
        recording_url: str | None = None,
    ) -> None:
        """Register call completion in Bitrix24."""
        status_code = RESULT_TO_BITRIX_STATUS.get(call.result, CALL_STATUS_NO_ANSWER)
        await self._bitrix.finish_call(
            call_id=bitrix_call_id,
            user_id=self._user_id,
            duration=call.duration_seconds,
            status_code=status_code,
        )
        if recording_url:
            await self._bitrix.attach_recording(
                call_id=bitrix_call_id,
                recording_url=recording_url,
            )

    async def push_lead_to_bitrix(self, lead: Lead) -> None:
        """Create or update CRM Lead in Bitrix24."""
        fields = {
            "NAME": lead.name or lead.phone,
            "PHONE": [{"VALUE": lead.phone, "VALUE_TYPE": "WORK"}],
            "SOURCE_ID": lead.source or "OTHER",
            "STATUS_ID": STATUS_TO_BITRIX.get(lead.status, "NEW"),
            "COMMENTS": (
                f"Source number: {lead.source_number}" if lead.source_number else ""
            ),
        }
        if not lead.bitrix_id:
            bitrix_id = await self._bitrix.create_lead(fields)
            lead.bitrix_id = bitrix_id
            await self._db.commit()
            logger.info(f"Lead {lead.id} created in Bitrix as id={bitrix_id}")
        else:
            await self._bitrix.update_lead(lead.bitrix_id, fields)
            logger.info(f"Lead {lead.id} (Bitrix {lead.bitrix_id}) updated")
