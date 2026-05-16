from datetime import datetime
from pydantic import BaseModel
from app.models.call import CallDirection, CallResult


class CallCreate(BaseModel):
    lead_id: int
    manager_extension: str


class CallResponse(BaseModel):
    id: int
    lead_id: int
    manager_id: str | None
    direction: CallDirection
    result: CallResult | None
    duration_seconds: int
    recording_path: str | None
    asterisk_unique_id: str | None
    started_at: datetime
    ended_at: datetime | None

    model_config = {"from_attributes": True}
