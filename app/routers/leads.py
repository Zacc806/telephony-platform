from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
import logging
from fastapi import Query
from app.database import get_db
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatusUpdate
from app.schemas.call import CallResponse
from app.models.lead import LeadStatus
from app.services.lead_service import LeadService
from app.services.call_service import CallService
from app.tasks.call_tasks import dial_lead
from app.tasks.sync_tasks import push_lead_to_bitrix

router = APIRouter(prefix="/leads", tags=["leads"])
logger = logging.getLogger(__name__)


@router.post("/", response_model=LeadResponse, status_code=201)
async def create_lead(data: LeadCreate, db: AsyncSession = Depends(get_db)):
    """
    Create a new lead and immediately schedule the first call attempt.
    
    NOTE: The lead must have assigned_manager_id set (either via API field,
    Bitrix webhook, or manual assignment) for automatic dialing to proceed.
    If not set, the beat task will skip the lead with a warning.
    """
    service = LeadService(db)
    lead = await service.create_lead(data)

    # Schedule only if not a duplicate in an active status
    if not lead.is_duplicate:
        if lead.assigned_manager_id:
            dial_lead.apply_async(
                kwargs={
                    "lead_id": lead.id,
                    "manager_extension": lead.assigned_manager_id,
                },
                countdown=0,
            )
        else:
            logger.warning(
                f"Lead {lead.id} created without assigned_manager_id; "
                "skipping auto-dial. Assign manager via Bitrix or API."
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


@router.get("/{lead_id}/calls", response_model=list[CallResponse])
async def get_lead_calls(
    lead_id: int,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Call history for a single lead, newest-first."""
    service = LeadService(db)
    if not await service.get_lead(lead_id):
        raise HTTPException(status_code=404, detail="Lead not found")
    return await CallService(db).list_calls(lead_id=lead_id, limit=limit, offset=offset)


@router.patch("/{lead_id}/status", response_model=LeadResponse)
async def update_lead_status(
    lead_id: int, update: LeadStatusUpdate, db: AsyncSession = Depends(get_db)
):
    """
    Update lead status (manager closed/rescheduled/rejected).
    
    When scheduling a callback, the lead must have assigned_manager_id set,
    otherwise the callback will fail to schedule.
    """
    service = LeadService(db)
    lead = await service.update_status(lead_id, update)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Schedule callback if manager set a specific callback time
    if update.status == LeadStatus.SCHEDULED and update.scheduled_at:
        if not lead.assigned_manager_id:
            logger.warning(
                f"Lead {lead.id} scheduled callback without assigned_manager_id; "
                "the beat task will skip it."
            )
            return lead
        
        now = datetime.now(timezone.utc)
        delay_seconds = max(0, int((update.scheduled_at - now).total_seconds()))
        dial_lead.apply_async(
            kwargs={
                "lead_id": lead.id,
                "manager_extension": lead.assigned_manager_id,
            },
            countdown=delay_seconds,
        )

    return lead
