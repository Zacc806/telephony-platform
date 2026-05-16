import logging
from app.worker import celery_app
from app.config import settings
from app.utils.async_utils import run_async

logger = logging.getLogger(__name__)


async def send_whatsapp_notification(lead_id: int, phone: str) -> None:
    """
    Send WhatsApp follow-up to a lead after all call attempts exhausted.
    Uses Meta WhatsApp Business Cloud API.
    Gracefully no-ops if WHATSAPP_TOKEN is not configured.
    """
    from app.clients.whatsapp import WhatsAppClient
    from app.clients.telegram import TelegramClient
    from app.services.notification_service import NotificationService

    whatsapp = WhatsAppClient(
        token=settings.whatsapp_token,
        phone_id=settings.whatsapp_phone_id,
        from_number=settings.whatsapp_from_number,
    )
    telegram = TelegramClient(
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )
    svc = NotificationService(whatsapp, telegram)
    try:
        await svc.send_lead_whatsapp(phone=phone, lead_id=lead_id)
    finally:
        await whatsapp.close()
        await telegram.close()


@celery_app.task(name="app.tasks.notification_tasks.send_whatsapp_task")
def send_whatsapp_task(lead_id: int, phone: str) -> None:
    """Celery task: send WhatsApp follow-up after all call attempts exhausted."""
    run_async(send_whatsapp_notification(lead_id=lead_id, phone=phone))


async def send_supervisor_alert_async(alert_type_value: str, **kwargs) -> None:
    """Send Telegram alert to supervisor. alert_type_value = AlertType.value string."""
    from app.clients.whatsapp import WhatsAppClient
    from app.clients.telegram import TelegramClient
    from app.services.notification_service import NotificationService, AlertType

    try:
        alert_type = AlertType(alert_type_value)
    except ValueError:
        logger.warning(f"Unknown alert type: {alert_type_value}")
        return

    # No-op WhatsApp client (unconfigured = skips all sends)
    whatsapp = WhatsAppClient(token="", phone_id="", from_number="")
    telegram = TelegramClient(
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )
    svc = NotificationService(whatsapp, telegram)
    try:
        await svc.send_telegram_alert(alert_type, **kwargs)
    finally:
        await telegram.close()
        # No need to close whatsapp — it was never opened (no HTTP connections)


@celery_app.task(name="app.tasks.notification_tasks.send_telegram_alert")
def send_telegram_alert(alert_type: str, **kwargs) -> None:
    """
    Celery task: send Telegram alert to supervisor.
    Usage:
      send_telegram_alert.delay("queue_overflow", lead_count=5, wait_minutes=4)
      send_telegram_alert.delay("sip_failure")
      send_telegram_alert.delay("manager_offline", manager_id="101", leads_reassigned=3)
    """
    run_async(send_supervisor_alert_async(alert_type, **kwargs))
