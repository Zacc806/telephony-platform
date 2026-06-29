from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead, LeadStatus
from app.models.funnel import FunnelStage
from app.models.transition_rule import TriggerType
from app.models.transition_log import LeadTransitionLog
from app.schemas.lead import LeadCreate, LeadStatusUpdate
import logging

logger = logging.getLogger(__name__)


class LeadService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def create_lead(self, data: LeadCreate) -> Lead:
        """
        Create or reactivate a lead.

        Duplicate rules (per business regulation):
        - IN_PROGRESS / MEETING / SCHEDULED → return existing, mark as duplicate
        - REJECTED / UNAVAILABLE → reactivate existing lead (reset to NEW)
        - No existing lead → create new
        """
        existing = await self._find_by_phone(data.phone)

        if existing:
            if existing.status in (LeadStatus.IN_PROGRESS, LeadStatus.MEETING, LeadStatus.SCHEDULED):
                logger.info(f"Duplicate lead in active status: phone={data.phone}, existing_id={existing.id}")
                existing.is_duplicate = True
                await self._db.commit()
                return existing

            if existing.status in (LeadStatus.REJECTED, LeadStatus.UNAVAILABLE):
                logger.info(f"Reactivating lead: phone={data.phone}, id={existing.id}, prev_status={existing.status}")
                await self._log_transition(
                    existing,
                    TriggerType.REACTIVATION,
                    to_status=LeadStatus.NEW,
                    to_funnel_stage=FunnelStage.R0,
                )
                existing.status = LeadStatus.NEW
                existing.funnel_stage = FunnelStage.R0
                existing.attempt_count = 0
                existing.reject_reason = None
                existing.is_duplicate = False
                if data.bitrix_id:
                    existing.bitrix_id = data.bitrix_id
                if data.source:
                    existing.source = data.source
                if data.source_number:
                    existing.source_number = data.source_number
                await self._db.commit()
                await self._db.refresh(existing)
                return existing

        # No existing lead — create fresh
        lead = Lead(
            phone=data.phone,
            name=data.name,
            source=data.source,
            source_number=data.source_number,
            bitrix_id=data.bitrix_id,
            status=LeadStatus.NEW,
            attempt_count=0,
            is_duplicate=False,
        )
        self._db.add(lead)
        await self._db.commit()
        await self._db.refresh(lead)
        logger.info(f"Lead created: id={lead.id}, phone={lead.phone}, source={lead.source}")
        return lead

    async def get_lead(self, lead_id: int) -> Lead | None:
        result = await self._db.execute(select(Lead).where(Lead.id == lead_id))
        return result.scalar_one_or_none()

    async def update_status(self, lead_id: int, update: LeadStatusUpdate) -> Lead | None:
        lead = await self.get_lead(lead_id)
        if not lead:
            return None
        await self._log_transition(
            lead, TriggerType.MANUAL,
            to_status=update.status,
            to_funnel_stage=update.funnel_stage,
        )
        lead.status = update.status
        if update.funnel_stage is not None:
            lead.funnel_stage = update.funnel_stage
        if update.reject_reason is not None:
            lead.reject_reason = update.reject_reason
        if update.scheduled_at is not None:
            lead.scheduled_at = update.scheduled_at
        if update.assigned_manager_id is not None:
            lead.assigned_manager_id = update.assigned_manager_id
        await self._db.commit()
        await self._db.refresh(lead)
        return lead

    async def _log_transition(
        self,
        lead: Lead,
        trigger_type: TriggerType,
        to_status: LeadStatus | None = None,
        to_funnel_stage: FunnelStage | None = None,
    ) -> None:
        """
        Write an audit-log row for a manual/reactivation transition (log-only —
        the status change itself stays permissive, so no rule matching here).
        """
        self._db.add(LeadTransitionLog(
            lead_id=lead.id,
            from_status=lead.status,
            to_status=to_status,
            from_funnel_stage=lead.funnel_stage,
            to_funnel_stage=to_funnel_stage,
            trigger_type=trigger_type,
            details={"source": "lead_service"},
        ))

    async def increment_attempt(self, lead_id: int) -> Lead | None:
        lead = await self.get_lead(lead_id)
        if not lead:
            return None
        lead.attempt_count += 1
        await self._db.commit()
        return lead

    async def _find_by_phone(self, phone: str) -> Lead | None:
        result = await self._db.execute(
            select(Lead).where(Lead.phone == phone).order_by(Lead.created_at.desc()).limit(1)
        )
        return result.scalars().first()
