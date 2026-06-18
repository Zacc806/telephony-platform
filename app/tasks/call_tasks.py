import logging
import uuid
import app.services.ami as ami_module
from app.worker import celery_app
from app.database import AsyncSessionLocal
from app.services.ami import AmiService, connect_ami
from app.services.lead_service import LeadService
from app.models.call import Call, CallDirection
from app.models.lead import LeadStatus
from app.utils.async_utils import run_async

logger = logging.getLogger(__name__)

NON_CALLABLE_STATUSES = {
    LeadStatus.REJECTED.value,
    LeadStatus.MEETING.value,
    LeadStatus.UNAVAILABLE.value,
    LeadStatus.MESSENGER.value,
}


async def execute_call(lead_id: int, manager_extension: str) -> None:
    """
    Core async call logic. Called from dial_lead Celery task.
    Opens its own DB session (Celery workers are separate processes).
    """
    async with AsyncSessionLocal() as db:
        lead_svc = LeadService(db)
        lead = await lead_svc.get_lead(lead_id)

        if not lead:
            logger.warning(f"execute_call: lead {lead_id} not found, skipping")
            return

        if lead.status.value in NON_CALLABLE_STATUSES:
            logger.info(
                f"execute_call: lead {lead_id} status={lead.status.value}, skipping"
            )
            return

        # Connect AMI if not yet connected in this worker process
        if ami_module.manager is None:
            await connect_ami()

        ami = AmiService(ami_module.manager)

        # Create the Call row up front, keyed by a correlation token we hand to
        # the dialplan as CALL_TOKEN. Asterisk echoes it back to
        # /webhooks/call-result as asterisk_unique_id, which is how the result
        # gets matched to this row (and the next dial scheduled).
        call_token = uuid.uuid4().hex
        call = Call(
            lead_id=lead_id,
            manager_id=manager_extension,
            direction=CallDirection.OUTBOUND,
            asterisk_unique_id=call_token,
        )
        db.add(call)
        await db.commit()

        try:
            result = await ami.originate_call(
                phone=lead.phone,
                manager_extension=manager_extension,
                lead_id=lead_id,
                call_token=call_token,
            )
            await lead_svc.increment_attempt(lead_id)
            logger.info(f"Call initiated for lead {lead_id}: {result}")
        except Exception as e:
            # Originate failed — drop the orphaned Call row so no dangling
            # result-less call lingers, then let dial_lead retry.
            await db.delete(call)
            await db.commit()
            logger.error(f"AMI originate failed for lead {lead_id}: {e}")
            raise


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    name="app.tasks.call_tasks.dial_lead",
)
def dial_lead(self, lead_id: int, manager_extension: str = "101") -> None:
    """Celery task: call a lead. Auto-retries up to 3 times on AMI error."""
    try:
        run_async(execute_call(lead_id=lead_id, manager_extension=manager_extension))
    except Exception as exc:
        logger.error(f"dial_lead failed for lead {lead_id}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(name="app.tasks.call_tasks.scan_and_schedule_new_leads")
def scan_and_schedule_new_leads() -> None:
    """
    Beat task: every 60s scan NEW leads and schedule immediate first call.
    Manager extension "101" is the default — will be improved in Subproject 4
    when Bitrix24 integration provides real manager assignment.
    """
    async def _scan():
        from sqlalchemy import select, update
        from sqlalchemy.dialects.postgresql import insert
        from app.models.lead import Lead
        from app.models.transition_log import LeadTransitionLog
        from app.models.transition_rule import TriggerType
        async with AsyncSessionLocal() as db:
            # SELECT FOR UPDATE SKIP LOCKED — atomic claim, prevents double-scheduling
            result = await db.execute(
                select(Lead)
                .where(Lead.status == LeadStatus.NEW)
                .limit(50)
                .with_for_update(skip_locked=True)
            )
            new_leads = result.scalars().all()
            for lead in new_leads:
                db.add(LeadTransitionLog(
                    lead_id=lead.id,
                    from_status=LeadStatus.NEW,
                    to_status=LeadStatus.IN_PROGRESS,
                    trigger_type=TriggerType.SCAN,
                    details={"source": "scan_new"},
                ))
                lead.status = LeadStatus.IN_PROGRESS
                dial_lead.apply_async(
                    kwargs={"lead_id": lead.id, "manager_extension": "101"},
                    countdown=0,
                )
                logger.info(f"Scheduled immediate call for new lead {lead.id}")
            await db.commit()
            # Alert supervisor if queue is overflowing (10+ new leads waiting)
            if len(new_leads) >= 10:
                from app.tasks.notification_tasks import send_telegram_alert
                send_telegram_alert.apply_async(
                    kwargs={
                        "alert_type": "queue_overflow",
                        "lead_count": len(new_leads),
                        "wait_minutes": 2,
                    },
                    countdown=0,
                )
            logger.info(
                f"scan_and_schedule_new_leads: {len(new_leads)} leads scheduled"
            )

    async def _scan_scheduled():
        """Pick up SCHEDULED leads where scheduled_at has passed."""
        from sqlalchemy import select
        from app.models.lead import Lead
        from app.models.transition_log import LeadTransitionLog
        from app.models.transition_rule import TriggerType
        from datetime import datetime, timezone
        async with AsyncSessionLocal() as db:
            now = datetime.now(timezone.utc)
            result = await db.execute(
                select(Lead)
                .where(
                    Lead.status == LeadStatus.SCHEDULED,
                    Lead.scheduled_at <= now,
                    Lead.scheduled_at.isnot(None),
                )
                .with_for_update(skip_locked=True)
                .limit(20)
            )
            overdue_leads = result.scalars().all()
            for lead in overdue_leads:
                db.add(LeadTransitionLog(
                    lead_id=lead.id,
                    from_status=LeadStatus.SCHEDULED,
                    to_status=LeadStatus.IN_PROGRESS,
                    trigger_type=TriggerType.SCAN,
                    details={"source": "scan_scheduled"},
                ))
                lead.status = LeadStatus.IN_PROGRESS
                dial_lead.apply_async(
                    kwargs={
                        "lead_id": lead.id,
                        "manager_extension": lead.assigned_manager_id or "101",
                    },
                    countdown=0,
                )
                logger.info(
                    f"Scheduled callback triggered for lead {lead.id} "
                    f"(was due at {lead.scheduled_at})"
                )
            await db.commit()
            if overdue_leads:
                logger.info(f"scan_scheduled: {len(overdue_leads)} overdue callbacks dispatched")

    run_async(_scan())
    run_async(_scan_scheduled())  # also handle overdue scheduled callbacks
