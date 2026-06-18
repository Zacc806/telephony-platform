from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, Enum, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.models.lead import LeadStatus
from app.models.funnel import FunnelStage
from app.models.transition_rule import TriggerType


class LeadTransitionLog(Base):
    """
    Audit trail: one row per lead status-transition evaluation. Written by the
    caller (engine builds the unpersisted row, caller adds it and commits).
    """
    __tablename__ = "lead_transition_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("leads.id"), index=True
    )
    from_status: Mapped[LeadStatus | None] = mapped_column(
        Enum(LeadStatus, name="leadstatus")
    )
    to_status: Mapped[LeadStatus | None] = mapped_column(
        Enum(LeadStatus, name="leadstatus")
    )
    from_funnel_stage: Mapped[FunnelStage | None] = mapped_column(
        Enum(FunnelStage, name="funnelstage")
    )
    to_funnel_stage: Mapped[FunnelStage | None] = mapped_column(
        Enum(FunnelStage, name="funnelstage")
    )
    trigger_type: Mapped[TriggerType] = mapped_column(Enum(TriggerType))
    rule_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("transition_rule.id")
    )
    call_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("calls.id"), index=True
    )
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
