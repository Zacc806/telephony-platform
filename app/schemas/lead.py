from datetime import datetime
from pydantic import BaseModel, field_validator
from app.models.lead import LeadStatus


class LeadCreate(BaseModel):
    phone: str
    name: str | None = None
    source: str | None = None
    source_number: str | None = None
    bitrix_id: str | None = None

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, v: str) -> str:
        phone = v.strip().replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if phone.startswith("8") and len(phone) == 11:
            phone = "7" + phone[1:]
        if len(phone) == 10:
            phone = "7" + phone
        if not (phone.isdigit() and len(phone) == 11 and phone.startswith("7")):
            raise ValueError(f"Invalid phone: {v}")
        return phone


class LeadResponse(BaseModel):
    id: int
    phone: str
    name: str | None
    source: str | None
    status: LeadStatus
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
    reject_reason: str | None = None
    scheduled_at: datetime | None = None
    assigned_manager_id: str | None = None
