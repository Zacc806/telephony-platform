from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import TYPE_CHECKING

from sqlalchemy import String, DateTime, Integer, Enum, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base
from app.models.funnel import FunnelStage

if TYPE_CHECKING:
    from app.models.call import Call


class LeadStatus(PyEnum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    SCHEDULED = "scheduled"
    ANSWERED = "answered"
    MEETING = "meeting"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"
    MESSENGER = "messenger"


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True, unique=True)
    name: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str | None] = mapped_column(String(50))
    source_number: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus), default=LeadStatus.NEW, index=True
    )
    funnel_stage: Mapped[FunnelStage] = mapped_column(
        Enum(FunnelStage), default=FunnelStage.R0, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    assigned_manager_id: Mapped[str | None] = mapped_column(String(50))
    bitrix_id: Mapped[str | None] = mapped_column(String(50))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    calls: Mapped[list[Call]] = relationship("Call", back_populates="lead")
