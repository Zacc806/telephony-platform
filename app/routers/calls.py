import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.call import CallCreate, CallResponse, StatsResponse
from app.services.ami import get_ami_service, AmiService
from app.services.call_service import CallService
from app.services.lead_service import LeadService
from app.models.call import Call, CallDirection, CallResult
import logging

router = APIRouter(prefix="/calls", tags=["calls"])
logger = logging.getLogger(__name__)


@router.post("/dial", status_code=202)
async def dial(
    data: CallCreate,
    db: AsyncSession = Depends(get_db),
    ami: AmiService = Depends(get_ami_service),
):
    """
    Initiate outbound call from manager to client.
    Called from Bitrix24 when manager clicks 'Call' button.
    """
    lead_service = LeadService(db)
    lead = await lead_service.get_lead(data.lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Correlation token echoed back by the dialplan to /webhooks/call-result
    # (see AmiService.originate_call / asterisk [autodialer] context).
    call_token = uuid.uuid4().hex
    call = Call(
        lead_id=lead.id,
        manager_id=data.manager_extension,
        direction=CallDirection.OUTBOUND,
        asterisk_unique_id=call_token,
    )
    db.add(call)
    await db.commit()
    await db.refresh(call)

    try:
        result = await ami.originate_call(
            phone=lead.phone,
            manager_extension=data.manager_extension,
            lead_id=lead.id,
            call_token=call_token,
        )
    except Exception as e:
        # AMI failed — clean up the orphaned Call record
        await db.delete(call)
        await db.commit()
        logger.error(f"AMI originate failed for lead {lead.id}: {e}")
        raise HTTPException(status_code=503, detail="Call initiation failed.")

    await lead_service.increment_attempt(lead.id)

    return {"call_id": call.id, "ami_response": result}


@router.get("/queue-status")
async def queue_status(ami: AmiService = Depends(get_ami_service)):
    """Get manager queue status (how many online, how many waiting)."""
    return await ami.get_queue_status()


@router.get("/stats", response_model=StatsResponse)
async def stats(db: AsyncSession = Depends(get_db)):
    """Aggregated operational snapshot: leads by status/funnel, recent call
    outcomes, and attempt distribution. Powers the monitoring dashboard."""
    return await CallService(db).stats()


@router.get("", response_model=list[CallResponse])
async def list_calls(
    lead_id: int | None = None,
    result: CallResult | None = None,
    direction: CallDirection | None = None,
    since: datetime | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List calls newest-first. Filter by lead, result, direction, or start time."""
    return await CallService(db).list_calls(
        lead_id=lead_id,
        result=result,
        direction=direction,
        since=since,
        limit=limit,
        offset=offset,
    )
