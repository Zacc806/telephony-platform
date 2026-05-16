from datetime import datetime
from pydantic import BaseModel


class TrackingNumberCreate(BaseModel):
    phone_number: str
    channel: str
    description: str | None = None
    is_active: bool = True


class TrackingNumberResponse(BaseModel):
    id: int
    phone_number: str
    channel: str
    description: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TrackingNumberUpdate(BaseModel):
    channel: str | None = None
    description: str | None = None
    is_active: bool | None = None
