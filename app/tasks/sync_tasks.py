import asyncio
import logging
from app.worker import celery_app
from app.database import AsyncSessionLocal
from app.config import settings

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.sync_tasks.sync_call_to_bitrix",
    max_retries=3,
    default_retry_delay=60,
    bind=True,
)
def sync_call_to_bitrix(
    self,
    call_id: int,
    bitrix_call_id: str,
    recording_url: str | None = None,
) -> None:
    """Celery task: sync completed call result to Bitrix24."""
    async def _sync():
        from sqlalchemy import select
        from app.models.call import Call
        from app.clients.bitrix import BitrixClient
        from app.services.bitrix_sync_service import BitrixSyncService

        if not settings.bitrix_webhook_url:
            logger.info("Bitrix webhook URL not configured, skipping sync")
            return

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Call).where(Call.id == call_id))
            call = result.scalar_one_or_none()
            if not call:
                logger.warning(f"sync_call_to_bitrix: call {call_id} not found")
                return

            bitrix = BitrixClient(settings.bitrix_webhook_url)
            try:
                svc = BitrixSyncService(db, bitrix, settings.bitrix_user_id)
                await svc.sync_call_finish(
                    bitrix_call_id=bitrix_call_id,
                    call=call,
                    recording_url=recording_url,
                )
            finally:
                await bitrix.close()

    try:
        _run_async(_sync())
    except Exception as exc:
        logger.error(f"sync_call_to_bitrix failed: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.sync_tasks.push_lead_to_bitrix",
    max_retries=3,
    default_retry_delay=60,
    bind=True,
)
def push_lead_to_bitrix(self, lead_id: int) -> None:
    """Celery task: create or update lead in Bitrix24 CRM."""
    async def _push():
        from sqlalchemy import select
        from app.models.lead import Lead
        from app.clients.bitrix import BitrixClient
        from app.services.bitrix_sync_service import BitrixSyncService

        if not settings.bitrix_webhook_url:
            logger.info("Bitrix webhook URL not configured, skipping push")
            return

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            if not lead:
                logger.warning(f"push_lead_to_bitrix: lead {lead_id} not found")
                return

            bitrix = BitrixClient(settings.bitrix_webhook_url)
            try:
                svc = BitrixSyncService(db, bitrix, settings.bitrix_user_id)
                await svc.push_lead_to_bitrix(lead)
            finally:
                await bitrix.close()

    try:
        _run_async(_push())
    except Exception as exc:
        logger.error(f"push_lead_to_bitrix failed: {exc}")
        raise self.retry(exc=exc)
