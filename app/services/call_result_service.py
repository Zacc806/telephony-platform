from dataclasses import dataclass
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult
from app.services.scheduler import SchedulerService
import logging

logger = logging.getLogger(__name__)

DROPPED_RETRY_SECONDS = 60


@dataclass
class CallAction:
    schedule_next_call: bool = False
    next_attempt: int = 0
    delay_seconds: int = 0
    send_whatsapp: bool = False


class CallResultService:
    def __init__(self, db: AsyncSession):
        self._db = db
        self._scheduler = SchedulerService()

    async def process_result(self, lead: Lead, call: Call, now: datetime) -> CallAction:
        """
        Process call result and return next action.
        Updates lead status in-memory only — caller must commit.
        """
        if call.result == CallResult.DROPPED:
            # Dropped call does not count as an attempt — retry immediately
            return CallAction(
                schedule_next_call=True,
                next_attempt=lead.attempt_count,
                delay_seconds=DROPPED_RETRY_SECONDS,
            )

        if call.result == CallResult.ANSWERED:
            lead.status = LeadStatus.ANSWERED
            return CallAction(schedule_next_call=False)

        if call.result in (CallResult.NO_ANSWER, CallResult.BUSY, CallResult.FAILED):
            next_attempt = lead.attempt_count + 1
            schedule = self._scheduler.next_call_time(attempt=next_attempt, now=now)

            if schedule.is_exhausted:
                lead.status = LeadStatus.UNAVAILABLE
                return CallAction(schedule_next_call=False)

            if schedule.send_whatsapp:
                lead.status = LeadStatus.MESSENGER
                return CallAction(send_whatsapp=True)

            return CallAction(
                schedule_next_call=True,
                next_attempt=next_attempt,
                delay_seconds=schedule.delay_seconds,
            )

        logger.warning(f"Unknown call result {call.result} for lead {lead.id}")
        return CallAction(schedule_next_call=False)
