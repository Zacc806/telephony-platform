import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.call import Call, CallResult
from app.models.lead import Lead
from app.services.call_result_service import CallResultService
from app.tasks.call_tasks import dial_lead
from app.tasks.notification_tasks import send_whatsapp_task

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = logging.getLogger(__name__)


class CallResultPayload(BaseModel):
    asterisk_unique_id: str
    result: str
    duration_seconds: int = 0


async def process_call_result_async(
    payload: CallResultPayload,
    db: AsyncSession,
) -> dict:
    """
    Process a completed call result:
    1. Find Call by asterisk_unique_id
    2. Update Call.result + duration + ended_at
    3. Load Lead
    4. Run CallResultService.process_result()
    5. Schedule next action via Celery
    """
    result = await db.execute(
        select(Call).where(Call.asterisk_unique_id == payload.asterisk_unique_id)
    )
    call = result.scalar_one_or_none()
    if not call:
        raise ValueError(f"Call not found: {payload.asterisk_unique_id}")

    try:
        call.result = CallResult(payload.result)
    except ValueError:
        raise ValueError(f"Unknown call result: {payload.result}")

    call.duration_seconds = payload.duration_seconds
    call.ended_at = datetime.now(timezone.utc)

    lead_result = await db.execute(select(Lead).where(Lead.id == call.lead_id))
    lead = lead_result.scalar_one_or_none()
    if not lead:
        raise ValueError(f"Lead not found for call {call.id}")

    svc = CallResultService(db)
    action = await svc.process_result(
        lead=lead, call=call, now=datetime.now(timezone.utc)
    )
    await db.commit()

    if action.schedule_next_call:
        dial_lead.apply_async(
            kwargs={
                "lead_id": lead.id,
                "manager_extension": call.manager_id or "101",
            },
            countdown=action.delay_seconds,
        )
        logger.info(
            f"Scheduled next call for lead {lead.id} "
            f"in {action.delay_seconds}s (attempt {action.next_attempt})"
        )

    if action.send_whatsapp:
        send_whatsapp_task.apply_async(
            kwargs={"lead_id": lead.id, "phone": lead.phone},
            countdown=0,
        )
        logger.info(f"Scheduled WhatsApp for lead {lead.id}")

    return {
        "lead_id": lead.id,
        "lead_status": lead.status.value,
        "next_action": (
            "call" if action.schedule_next_call else
            "whatsapp" if action.send_whatsapp else
            "none"
        ),
        "delay_seconds": action.delay_seconds,
    }


@router.post("/call-result")
async def call_result_webhook(
    payload: CallResultPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook from Asterisk/AMI: result of a completed call.
    Asterisk sends this after Hangup via AGI or ARI.
    """
    try:
        return await process_call_result_async(payload, db)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── INBOUND CALLS ─────────────────────────────────────────────────────────


class InboundCallPayload(BaseModel):
    caller_number: str         # client's phone number
    called_number: str         # Freedom virtual tracking number
    asterisk_unique_id: str


async def process_inbound_call_async(
    payload: InboundCallPayload,
    db: AsyncSession,
) -> dict:
    """
    Process an inbound call:
    1. Look up channel by called_number (call tracking)
    2. Create or find lead with channel tag
    3. Record inbound Call
    4. Return routing instructions for Asterisk
    """
    from app.services.tracking_service import TrackingService
    from app.services.lead_service import LeadService
    from app.schemas.lead import LeadCreate
    from app.models.call import Call, CallDirection
    from app.utils.phone import normalize_phone

    try:
        caller = normalize_phone(payload.caller_number)
    except ValueError:
        caller = payload.caller_number  # non-standard format — keep as-is

    tracking_svc = TrackingService(db)
    channel = await tracking_svc.lookup_channel(payload.called_number)

    lead_svc = LeadService(db)
    lead = await lead_svc.create_lead(LeadCreate(
        phone=caller,
        source=channel,
        source_number=payload.called_number,
    ))

    call = Call(
        lead_id=lead.id,
        direction=CallDirection.INBOUND,
        asterisk_unique_id=payload.asterisk_unique_id,
    )
    db.add(call)
    await db.commit()

    action = "existing_lead" if lead.is_duplicate else "queued"
    logger.info(
        f"Inbound call: caller={caller}, channel={channel}, "
        f"lead_id={lead.id}, action={action}"
    )

    return {
        "lead_id": lead.id,
        "channel": channel,
        "action": action,
    }


@router.post("/inbound-call")
async def inbound_call_webhook(
    payload: InboundCallPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook from Asterisk: incoming call received on a tracking number.
    Called from Asterisk dialplan via AGI/ARI before routing to queue.
    """
    try:
        return await process_inbound_call_async(payload, db)
    except Exception as e:
        logger.error(f"inbound_call_webhook error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
