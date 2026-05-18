from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
from app.database import get_db
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatusUpdate
from app.models.lead import LeadStatus
from app.services.lead_service import LeadService
from app.tasks.call_tasks import dial_lead
from app.tasks.sync_tasks import push_lead_to_bitrix

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("/", response_model=LeadResponse, status_code=201)
async def create_lead(data: LeadCreate, db: AsyncSession = Depends(get_db)):
    """Create a new lead and immediately schedule the first call attempt."""
    service = LeadService(db)
    lead = await service.create_lead(data)

    # Schedule only if not a duplicate in an active status
    if not lead.is_duplicate:
        dial_lead.apply_async(
            kwargs={"lead_id": lead.id, "manager_extension": "101"},
            countdown=0,
        )
        push_lead_to_bitrix.apply_async(
            kwargs={"lead_id": lead.id},
            countdown=2,
        )

    return lead


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(lead_id: int, db: AsyncSession = Depends(get_db)):
    service = LeadService(db)
    lead = await service.get_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.patch("/{lead_id}/status", response_model=LeadResponse)
async def update_lead_status(
    lead_id: int, update: LeadStatusUpdate, db: AsyncSession = Depends(get_db)
):
    """Update lead status (manager closed/rescheduled/rejected)."""
    service = LeadService(db)
    lead = await service.update_status(lead_id, update)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Schedule callback if manager set a specific callback time
    if update.status == LeadStatus.SCHEDULED and update.scheduled_at:
        now = datetime.now(timezone.utc)
        delay_seconds = max(0, int((update.scheduled_at - now).total_seconds()))
        dial_lead.apply_async(
            kwargs={
                "lead_id": lead.id,
                "manager_extension": lead.assigned_manager_id or "101",
            },
            countdown=delay_seconds,
        )

    return lead
