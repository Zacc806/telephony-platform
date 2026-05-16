from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import TYPE_CHECKING

from sqlalchemy import String, DateTime, Integer, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base

if TYPE_CHECKING:
    from app.models.lead import Lead


class CallDirection(PyEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallResult(PyEnum):
    ANSWERED = "answered"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    DROPPED = "dropped"


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id"), index=True)
    manager_id: Mapped[str | None] = mapped_column(String(50))
    direction: Mapped[CallDirection] = mapped_column(Enum(CallDirection))
    result: Mapped[CallResult | None] = mapped_column(Enum(CallResult))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    recording_path: Mapped[str | None] = mapped_column(String(255))
    asterisk_unique_id: Mapped[str | None] = mapped_column(String(50), index=True, unique=True)
    bitrix_call_id: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lead: Mapped[Lead] = relationship("Lead", back_populates="calls")
