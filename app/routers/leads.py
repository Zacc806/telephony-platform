from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatusUpdate
from app.services.lead_service import LeadService

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("/", response_model=LeadResponse, status_code=201)
async def create_lead(data: LeadCreate, db: AsyncSession = Depends(get_db)):
    """Create a new lead. Checks for duplicates by phone number."""
    service = LeadService(db)
    return await service.create_lead(data)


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
    return lead
