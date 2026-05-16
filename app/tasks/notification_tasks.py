import asyncio
import logging
from app.worker import celery_app

logger = logging.getLogger(__name__)


async def send_whatsapp_notification(lead_id: int, phone: str) -> None:
    """
    Send WhatsApp message after all call attempts exhausted.
    Stub implementation — real WhatsApp Business API integration in Subproject 5.
    """
    message = (
        "Здравствуйте! Мы несколько раз пробовали до вас дозвониться "
        "по вашей заявке. Когда вам будет удобно поговорить?"
    )
    logger.info(
        f"[WhatsApp STUB] lead_id={lead_id}, phone={phone}, message='{message}'"
    )


@celery_app.task(name="app.tasks.notification_tasks.send_whatsapp_task")
def send_whatsapp_task(lead_id: int, phone: str) -> None:
    """Celery task wrapper for WhatsApp notification."""
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(
            send_whatsapp_notification(lead_id=lead_id, phone=phone)
        )
    finally:
        loop.close()
