import asyncio
import logging
import app.services.ami as ami_module
from app.worker import celery_app
from app.database import AsyncSessionLocal
from app.services.ami import AmiService, connect_ami
from app.services.lead_service import LeadService
from app.models.lead import LeadStatus

logger = logging.getLogger(__name__)

NON_CALLABLE_STATUSES = {
    LeadStatus.REJECTED.value,
    LeadStatus.MEETING.value,
    LeadStatus.UNAVAILABLE.value,
    LeadStatus.MESSENGER.value,
}


def _run_async(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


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

        try:
            result = await ami.originate_call(
                phone=lead.phone,
                manager_extension=manager_extension,
                lead_id=lead_id,
            )
            await lead_svc.increment_attempt(lead_id)
            logger.info(f"Call initiated for lead {lead_id}: {result}")
        except Exception as e:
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
        _run_async(execute_call(lead_id=lead_id, manager_extension=manager_extension))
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

    _run_async(_scan())
