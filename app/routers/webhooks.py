import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.call import Call, CallDirection, CallResult
from app.models.lead import Lead
from app.schemas.lead import LeadCreate
from app.services.call_result_service import CallResultService
from app.services.lead_service import LeadService
from app.services.tracking_service import TrackingService
from app.tasks.call_tasks import dial_lead
from app.tasks.notification_tasks import send_whatsapp_task
from app.utils.phone import normalize_phone
from app.config import settings
from app.security import constant_time_eq

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = logging.getLogger(__name__)


async def verify_webhook_secret(
    x_webhook_secret: str | None = Header(default=None),
) -> None:
    """
    Verify the shared secret header for internal webhooks.

    Fails closed: when WEBHOOK_SECRET is unset the webhook is rejected in
    production and only allowed when DEBUG is true (local development).
    """
    if not settings.webhook_secret:
        if settings.debug:
            return
        logger.error("WEBHOOK_SECRET is not configured; rejecting webhook. Set WEBHOOK_SECRET.")
        raise HTTPException(
            status_code=503,
            detail="Webhook authentication is not configured.",
        )
    if not constant_time_eq(x_webhook_secret, settings.webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")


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
    if action.log is not None:
        db.add(action.log)
    await db.commit()

    if action.schedule_next_call:
        # Use the manager from the original call, or lead's assigned manager
        manager_ext = call.manager_id or lead.assigned_manager_id
        if not manager_ext:
            logger.warning(
                f"Cannot schedule next call for lead {lead.id}: "
                "no manager_id in call and no assigned_manager_id on lead"
            )
        else:
            dial_lead.apply_async(
                kwargs={
                    "lead_id": lead.id,
                    "manager_extension": manager_ext,
                },
                countdown=action.delay_seconds,
            )
            logger.info(
                f"Scheduled next call for lead {lead.id} "
                f"in {action.delay_seconds}s (attempt {action.next_attempt}, manager={manager_ext})"
            )

    if action.send_whatsapp:
        send_whatsapp_task.apply_async(
            kwargs={"lead_id": lead.id, "phone": lead.phone},
            countdown=0,
        )
        logger.info(f"Scheduled WhatsApp for lead {lead.id}")

    # Sync call result to Bitrix24 if this call has a bitrix_call_id
    from app.tasks.sync_tasks import sync_call_to_bitrix, push_lead_to_bitrix
    if call.bitrix_call_id:
        sync_call_to_bitrix.apply_async(
            kwargs={
                "call_id": call.id,
                "bitrix_call_id": call.bitrix_call_id,
                "recording_url": call.recording_path,
            },
            countdown=0,
        )

    # Push the lead's new funnel stage to Bitrix24 when the engine advanced it
    # (only for leads already mirrored in Bitrix).
    if action.funnel_changed and lead.bitrix_id:
        push_lead_to_bitrix.apply_async(
            kwargs={"lead_id": lead.id},
            countdown=0,
        )
        logger.info(
            f"Lead {lead.id} funnel -> "
            f"{action.to_funnel_stage.value if action.to_funnel_stage else None}, "
            f"syncing to Bitrix"
        )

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
    _: None = Depends(verify_webhook_secret),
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
    4. Inbound calls are routed through the manager queue (Asterisk).
       No auto-dial is triggered here — the inbound call IS the initial contact.
    """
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
    _: None = Depends(verify_webhook_secret),
):
    """
    Webhook from Asterisk: incoming call received on a tracking number.
    Called from Asterisk dialplan via AGI/ARI before routing to queue.
    
    Inbound calls are routed through Queue(managers) in the dialplan and
    managed by Asterisk queue logic. This webhook just registers the lead
    in our system for tracking and CRM sync purposes.
    """
    try:
        return await process_inbound_call_async(payload, db)
    except Exception as e:
        logger.error(f"inbound_call_webhook error: {e}")
        raise HTTPException(status_code=500, detail="Internal error processing inbound call.")


# ── BITRIX24 EVENTS ────────────────────────────────────────────────────────


class BitrixEventPayload(BaseModel):
    event: str
    data: dict = {}
    auth: dict = {}


def verify_bitrix_token(payload: "BitrixEventPayload") -> bool:
    """
    Validate the application_token Bitrix24 includes in outgoing-webhook
    payloads. Fails closed: when BITRIX_APPLICATION_TOKEN is unset the request
    is rejected in production and only accepted when DEBUG is true.
    """
    if not settings.bitrix_application_token:
        return settings.debug
    return constant_time_eq(
        payload.auth.get("application_token"),
        settings.bitrix_application_token,
    )


async def handle_bitrix_event_async(
    payload: BitrixEventPayload,
    db: AsyncSession,
) -> dict:
    """
    Handle incoming events from Bitrix24.

    Supported:
    - ONCRMLEADCALLADD: call button pressed -> dial_lead with explicit MANAGER_ID
    - ONCRMLEADADD: new lead in Bitrix -> create local lead
    Other events are gracefully ignored.
    """
    event = payload.event
    fields = payload.data.get("FIELDS", {})

    if event == "ONCRMLEADCALLADD":
        lead_bitrix_id = fields.get("LEAD_ID")
        phone = fields.get("PHONE")
        manager_id = fields.get("MANAGER_ID")

        if phone and lead_bitrix_id:
            if not manager_id:
                logger.warning(
                    f"ONCRMLEADCALLADD: missing MANAGER_ID in Bitrix payload for lead {lead_bitrix_id}. "
                    "Cannot dial without explicit manager assignment."
                )
                return {"status": "ok", "action": "ignored", "reason": "missing_manager_id"}

            result = await db.execute(
                select(Lead).where(Lead.bitrix_id == lead_bitrix_id)
            )
            lead = result.scalar_one_or_none()

            if not lead:
                lead_svc = LeadService(db)
                lead = await lead_svc.create_lead(LeadCreate(
                    phone=phone,
                    bitrix_id=lead_bitrix_id,
                ))
                # Update with manager assignment from Bitrix
                lead.assigned_manager_id = manager_id
                await db.commit()
            else:
                # Update existing lead with manager assignment
                lead.assigned_manager_id = manager_id
                await db.commit()

            dial_lead.apply_async(
                kwargs={"lead_id": lead.id, "manager_extension": manager_id},
                countdown=0,
            )
            logger.info(
                f"Bitrix call button: lead={lead.id} "
                f"(bitrix={lead_bitrix_id}), manager={manager_id}"
            )
            return {"status": "ok", "action": "dial_queued", "lead_id": lead.id}
        else:
            logger.warning(
                f"ONCRMLEADCALLADD missing phone or lead_id: "
                f"phone={phone!r}, lead_bitrix_id={lead_bitrix_id!r}"
            )
            return {"status": "ok", "action": "ignored", "reason": "missing_fields"}

    elif event == "ONCRMLEADADD":
        bitrix_id = str(fields.get("ID", ""))
        name = fields.get("NAME", "")
        phone_list = fields.get("PHONE", [])
        phone = phone_list[0].get("VALUE", "") if phone_list else ""
        source = fields.get("SOURCE_ID", "bitrix")
        manager_id = fields.get("MANAGER_ID")

        if phone and bitrix_id:
            lead_svc = LeadService(db)
            try:
                lead = await lead_svc.create_lead(LeadCreate(
                    phone=phone,
                    name=name,
                    source=source,
                    bitrix_id=bitrix_id,
                ))
                # Assign manager from Bitrix if provided
                if manager_id:
                    lead.assigned_manager_id = manager_id
                    await db.commit()
                logger.info(
                    f"Bitrix ONCRMLEADADD: local lead {lead.id} created "
                    f"(manager={manager_id or 'unassigned'})"
                )
                return {"status": "ok", "action": "lead_synced", "lead_id": lead.id}
            except Exception as e:
                logger.warning(f"ONCRMLEADADD sync failed: {e}")
                return {"status": "ok", "action": "lead_sync_failed"}

    logger.debug(f"Bitrix event ignored: {event}")
    return {"status": "ok", "action": "ignored"}


@router.post("/bitrix")
async def bitrix_webhook(
    payload: BitrixEventPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook receiver for Bitrix24 events.
    Register this URL in Bitrix24: Apps -> Webhooks -> Outgoing webhook.
    Always returns 200 to prevent Bitrix retries on our errors.
    """
    if not verify_bitrix_token(payload):
        # Return 200 so Bitrix does not enter a retry storm, but do nothing.
        logger.warning("Bitrix webhook rejected: invalid or missing application_token")
        return {"status": "error", "detail": "unauthorized"}
    try:
        return await handle_bitrix_event_async(payload, db)
    except Exception as e:
        logger.error(f"bitrix_webhook error: {e}")
        return {"status": "error", "detail": "internal_error"}


# ── CALL RECORDING PATH ──────────────────────────────────────────────────────


class CallRecordingPayload(BaseModel):
    asterisk_unique_id: str
    recording_path: str


async def process_recording_async(
    payload: CallRecordingPayload,
    db: AsyncSession,
) -> dict:
    """
    Store the Asterisk-generated recording path for a call.
    Called from Asterisk dialplan after MixMonitor completes.
    """
    result = await db.execute(
        select(Call).where(Call.asterisk_unique_id == payload.asterisk_unique_id)
    )
    call = result.scalar_one_or_none()
    if not call:
        logger.warning(
            f"Recording webhook: call not found for {payload.asterisk_unique_id}, "
            "ignoring recording path"
        )
        raise ValueError(f"Call not found: {payload.asterisk_unique_id}")

    call.recording_path = payload.recording_path
    await db.commit()
    
    logger.info(
        f"Recorded call {call.id}: {payload.recording_path}"
    )
    
    return {"call_id": call.id, "recording_path": payload.recording_path}


@router.post("/recording")
async def recording_webhook(
    payload: CallRecordingPayload,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_webhook_secret),
):
    """
    Webhook from Asterisk: recording file path for a completed call.
    Called from Asterisk dialplan after MixMonitor writes the file.
    
    This endpoint captures the actual recording path so it can be attached
    to Bitrix24 via sync_call_to_bitrix.
    """
    try:
        return await process_recording_async(payload, db)
    except ValueError as e:
        logger.warning(f"Recording webhook error: {e}")
        # Return 200 so Asterisk doesn't retry
        return {"status": "warning", "detail": str(e)}
