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


# Legacy text message (for testing outside 24-hour window — will fail in prod)
WHATSAPP_LEAD_FOLLOWUP = (
    "Здравствуйте! Мы несколько раз пробовали до вас дозвониться "
    "по вашей заявке. Когда вам будет удобно поговорить? "
    "Ответьте на это сообщение или перезвоните нам."
)

# Production templates (HSM): must be pre-approved in Meta Business Account
# Template name must match the name configured in Bitrix/Voronka.
# See: https://developers.facebook.com/docs/whatsapp/cloud-api/messages/message-templates
WHATSAPP_TEMPLATES = {
    # Template name configured in the app/.env: WHATSAPP_LEAD_FOLLOWUP_TEMPLATE
    "lead_followup_ru": {
        "language": "ru",
        "description": "Day-3 follow-up message after call attempts exhausted",
        # Parameters: {{1}} = lead name or phone
    },
    "lead_followup_en": {
        "language": "en",
        "description": "Day-3 follow-up message (English)",
    },
}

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
    """
    Sends WhatsApp messages to clients (via HSM templates for production compliance)
    and Telegram alerts to supervisors.
    """

    def __init__(self, whatsapp: WhatsAppClient, telegram: TelegramClient):
        self._whatsapp = whatsapp
        self._telegram = telegram

    async def send_lead_whatsapp(
        self,
        phone: str,
        lead_id: int,
        template_name: str | None = None,
        language: str = "ru",
    ) -> None:
        """
        Send day-3 follow-up WhatsApp to a lead via HSM template.
        
        Args:
            phone: Lead phone number
            lead_id: Lead ID for logging
            template_name: Name of pre-approved WhatsApp template 
                          (e.g., "lead_followup_ru"). If None, falls back to text message.
            language: Template language code (e.g., "ru", "en")
        
        NOTE: Production compliance requires HSM templates. Free-form text messages
        only work within 24 hours of customer-initiated contact (WhatsApp service window).
        After 24h, Meta API blocks messages outside an approved template.
        """
        try:
            if template_name:
                # Production path: use pre-approved template
                msg_id = await self._whatsapp.send_template(
                    to_phone=phone,
                    template_name=template_name,
                    language_code=language,
                    parameters=None,  # For now, no params; extend per template needs
                )
                if msg_id:
                    logger.info(
                        f"WhatsApp HSM template '{template_name}' sent to lead {lead_id} "
                        f"({phone}): {msg_id}"
                    )
                else:
                    logger.info(
                        f"WhatsApp template skipped (not configured) for lead {lead_id}"
                    )
            else:
                # Fallback: text message (testing only, fails outside 24h window)
                logger.warning(
                    f"send_lead_whatsapp: no template_name provided for lead {lead_id}; "
                    "using text fallback (will fail outside 24h service window)"
                )
                msg_id = await self._whatsapp.send_message(
                    to_phone=phone,
                    text=WHATSAPP_LEAD_FOLLOWUP,
                )
                if msg_id:
                    logger.info(f"WhatsApp text sent to lead {lead_id} ({phone}): {msg_id}")
                else:
                    logger.info(f"WhatsApp skipped (not configured) for lead {lead_id}")
        except Exception as e:
            logger.error(f"WhatsApp send failed for lead {lead_id}: {e}")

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
