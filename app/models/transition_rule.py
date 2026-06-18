from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum as PyEnum

from sqlalchemy import String, DateTime, Integer, Enum, Text, Boolean, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.models.lead import LeadStatus
from app.models.call import CallResult
from app.models.funnel import FunnelStage


class TriggerType(PyEnum):
    """What kind of event invokes the transition engine."""
    CALL_RESULT = "call_result"   # a completed call's result arrived
    MANUAL = "manual"             # manager changed status via API
    INBOUND = "inbound"           # inbound call created/matched a lead
    SCAN = "scan"                 # beat task picked up NEW / overdue SCHEDULED
    REACTIVATION = "reactivation" # lead re-created while REJECTED/UNAVAILABLE


class DelayStrategy(PyEnum):
    """How the next-call delay (if any) is computed for a rule."""
    NONE = "none"        # no call scheduled
    FIXED = "fixed"      # use fixed_delay_seconds
    REGIMEN = "regimen"  # defer to SchedulerService.next_call_time(attempt)


class TransitionRule(Base):
    """
    A single data-driven status-transition rule. Rows are matched (first by
    ascending priority, then id) against a (lead, event) pair by the
    TransitionEngine. Editable at runtime via the admin API.
    """
    __tablename__ = "transition_rule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)

    trigger_type: Mapped[TriggerType] = mapped_column(
        Enum(TriggerType), index=True
    )
    # NULL = matches any current lead status
    from_status: Mapped[LeadStatus | None] = mapped_column(
        Enum(LeadStatus, name="leadstatus"), index=True
    )
    # NULL = matches any current funnel stage
    from_funnel_stage: Mapped[FunnelStage | None] = mapped_column(
        Enum(FunnelStage, name="funnelstage"), index=True
    )
    # Only meaningful for CALL_RESULT triggers; NULL = any result
    call_result: Mapped[CallResult | None] = mapped_column(
        Enum(CallResult, name="callresult")
    )
    # Inclusive guard on the prospective attempt number; NULL = unbounded
    attempt_min: Mapped[int | None] = mapped_column(Integer)
    attempt_max: Mapped[int | None] = mapped_column(Integer)

    # NULL = leave lead.status unchanged (e.g. DROPPED retry)
    to_status: Mapped[LeadStatus | None] = mapped_column(
        Enum(LeadStatus, name="leadstatus")
    )
    # NULL = leave lead.funnel_stage unchanged
    to_funnel_stage: Mapped[FunnelStage | None] = mapped_column(
        Enum(FunnelStage, name="funnelstage")
    )
    # Ordered list of action specs, e.g. [{"type": "schedule_call"}]
    actions: Mapped[list] = mapped_column(JSON, default=list)

    delay_strategy: Mapped[DelayStrategy] = mapped_column(
        Enum(DelayStrategy), default=DelayStrategy.NONE
    )
    fixed_delay_seconds: Mapped[int] = mapped_column(Integer, default=0)
    increments_attempt: Mapped[bool] = mapped_column(Boolean, default=True)

    priority: Mapped[int] = mapped_column(Integer, default=100, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    description: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
