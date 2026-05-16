import logging
from enum import Enum
from app.clients.whatsapp import WhatsAppClient
from app.clients.telegram import TelegramClient

logger = logging.getLogger(__name__)


class AlertType(Enum):
    QUEUE_OVERFLOW = "queue_overflow"
    SIP_FAILURE = "sip_failure"
    MANAGER_OFFLINE = "manager_offline"
    HIGH_LOAD = "high_load"


WHATSAPP_LEAD_FOLLOWUP = (
    "Здравствуйте! Мы несколько раз пробовали до вас дозвониться "
    "по вашей заявке. Когда вам будет удобно поговорить? "
    "Ответьте на это сообщение или перезвоните нам."
)

TELEGRAM_TEMPLATES = {
    AlertType.QUEUE_OVERFLOW: (
        "⚠️ <b>Перегрузка очереди</b>\n"
        "Лидов ожидают: {lead_count}\n"
        "Ожидание: {wait_minutes} мин\n"
        "Требуется больше менеджеров на линии!"
    ),
    AlertType.SIP_FAILURE: (
        "🔴 <b>SIP-транк недоступен</b>\n"
        "Freedom SIP транк не отвечает.\n"
        "Переход на резервный канал. Проверьте статус оператора."
    ),
    AlertType.MANAGER_OFFLINE: (
        "⚡ <b>Менеджер ушёл офлайн</b>\n"
        "Менеджер: {manager_id}\n"
        "Перераспределено лидов: {leads_reassigned}"
    ),
    AlertType.HIGH_LOAD: (
        "📊 <b>Высокая нагрузка</b>\n"
        "Лидов в очереди: {queue_size}\n"
        "Подключите дополнительных менеджеров."
    ),
}


class NotificationService:
    """Sends WhatsApp messages to clients and Telegram alerts to supervisors."""

    def __init__(self, whatsapp: WhatsAppClient, telegram: TelegramClient):
        self._whatsapp = whatsapp
        self._telegram = telegram

    async def send_lead_whatsapp(self, phone: str, lead_id: int) -> None:
        """Send day-3 follow-up WhatsApp to a lead."""
        try:
            msg_id = await self._whatsapp.send_message(
                to_phone=phone,
                text=WHATSAPP_LEAD_FOLLOWUP,
            )
            if msg_id:
                logger.info(f"WhatsApp sent to lead {lead_id} ({phone}): {msg_id}")
            else:
                logger.info(f"WhatsApp skipped (not configured) for lead {lead_id}")
        except Exception as e:
            logger.error(f"WhatsApp failed for lead {lead_id}: {e}")

    async def send_telegram_alert(self, alert_type: AlertType, **kwargs) -> None:
        """Send alert to supervisor Telegram chat."""
        template = TELEGRAM_TEMPLATES.get(alert_type, "⚠️ Alert: {alert_type}")
        try:
            text = template.format(**kwargs)
        except KeyError as e:
            text = f"⚠️ Alert: {alert_type.value} (missing param: {e})"

        try:
            result = await self._telegram.send_alert(text)
            if result:
                logger.info(f"Telegram alert sent: {alert_type.value}")
            else:
                logger.debug(f"Telegram alert skipped (not configured): {alert_type.value}")
        except Exception as e:
            logger.error(f"Telegram alert failed ({alert_type.value}): {e}")
