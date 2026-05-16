from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.tracking_number import (
    TrackingNumberCreate,
    TrackingNumberResponse,
    TrackingNumberUpdate,
)
from app.services.tracking_service import TrackingService

router = APIRouter(prefix="/tracking-numbers", tags=["call-tracking"])


@router.post("/", response_model=TrackingNumberResponse, status_code=201)
async def create_tracking_number(
    data: TrackingNumberCreate, db: AsyncSession = Depends(get_db)
):
    """Add a new virtual tracking number mapped to a marketing channel."""
    svc = TrackingService(db)
    try:
        return await svc.create(data)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/", response_model=list[TrackingNumberResponse])
async def list_tracking_numbers(
    active_only: bool = True, db: AsyncSession = Depends(get_db)
):
    """List tracking numbers. Use ?active_only=false to include inactive."""
    svc = TrackingService(db)
    if active_only:
        return await svc.list_active()
    return await svc.list_all()


@router.get("/{tracking_id}", response_model=TrackingNumberResponse)
async def get_tracking_number(tracking_id: int, db: AsyncSession = Depends(get_db)):
    svc = TrackingService(db)
    tn = await svc.get(tracking_id)
    if not tn:
        raise HTTPException(status_code=404, detail="Tracking number not found")
    return tn


@router.patch("/{tracking_id}", response_model=TrackingNumberResponse)
async def update_tracking_number(
    tracking_id: int,
    data: TrackingNumberUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update channel, description, or active status."""
    svc = TrackingService(db)
    tn = await svc.update(tracking_id, data)
    if not tn:
        raise HTTPException(status_code=404, detail="Tracking number not found")
    return tn


@router.delete("/{tracking_id}", status_code=204)
async def delete_tracking_number(tracking_id: int, db: AsyncSession = Depends(get_db)):
    svc = TrackingService(db)
    deleted = await svc.delete(tracking_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Tracking number not found")
