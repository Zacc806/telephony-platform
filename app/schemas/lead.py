from datetime import datetime
from pydantic import BaseModel, field_validator
from app.models.lead import LeadStatus
from app.models.funnel import FunnelStage
from app.utils.phone import normalize_phone


class LeadCreate(BaseModel):
    phone: str
    name: str | None = None
    source: str | None = None
    source_number: str | None = None
    bitrix_id: str | None = None

    @field_validator("phone")
    @classmethod
    def normalize_phone_field(cls, v: str) -> str:
        try:
            return normalize_phone(v)
        except ValueError as e:
            raise ValueError(str(e))


class LeadResponse(BaseModel):
    id: int
    phone: str
    name: str | None
    source: str | None
    source_number: str | None  # added
    status: LeadStatus
    funnel_stage: FunnelStage
    attempt_count: int
    assigned_manager_id: str | None
    bitrix_id: str | None
    scheduled_at: datetime | None
    is_duplicate: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeadStatusUpdate(BaseModel):
    status: LeadStatus
    funnel_stage: FunnelStage | None = None
    reject_reason: str | None = None
    scheduled_at: datetime | None = None
    assigned_manager_id: str | None = None
