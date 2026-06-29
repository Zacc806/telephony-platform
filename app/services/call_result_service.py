from dataclasses import dataclass
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead
from app.models.call import Call
from app.models.funnel import FunnelStage
from app.models.transition_log import LeadTransitionLog
from app.models.transition_rule import TriggerType
from app.services.transition_engine import TransitionEngine, ActionType
import logging

logger = logging.getLogger(__name__)


@dataclass
class CallAction:
    schedule_next_call: bool = False
    next_attempt: int = 0
    delay_seconds: int = 0
    send_whatsapp: bool = False
    sync_bitrix: bool = False
    funnel_changed: bool = False
    to_funnel_stage: FunnelStage | None = None
    log: LeadTransitionLog | None = None


class CallResultService:
    def __init__(self, db: AsyncSession):
        self._db = db
        self._engine = TransitionEngine(db)

    async def process_result(self, lead: Lead, call: Call, now: datetime) -> CallAction:
        """
        Process call result and return next action.
        Delegates the decision to the DB-backed TransitionEngine, then adapts
        the outcome to the legacy CallAction shape. Updates lead status
        in-memory only — caller must commit (and persist action.log).
        """
        outcome = await self._engine.evaluate(
            lead=lead,
            trigger_type=TriggerType.CALL_RESULT,
            now=now,
            call=call,
        )

        return CallAction(
            schedule_next_call=outcome.has_action(ActionType.SCHEDULE_CALL),
            next_attempt=outcome.next_attempt,
            delay_seconds=outcome.delay_seconds,
            send_whatsapp=outcome.has_action(ActionType.SEND_WHATSAPP),
            sync_bitrix=outcome.has_action(ActionType.BITRIX_SYNC),
            funnel_changed=outcome.to_funnel_stage is not None,
            to_funnel_stage=outcome.to_funnel_stage,
            log=outcome.log,
        )
