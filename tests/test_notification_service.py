import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.notification_service import NotificationService, AlertType


@pytest.fixture
def mock_whatsapp():
    wa = MagicMock()
    wa.send_message = AsyncMock(return_value="wamid.test123")
    return wa


@pytest.fixture
def mock_telegram():
    tg = MagicMock()
    tg.send_alert = AsyncMock(return_value={"message_id": 42})
    return tg


@pytest.mark.asyncio
async def test_send_lead_whatsapp_formats_message(mock_whatsapp, mock_telegram):
    """send_lead_whatsapp sends the day-3 follow-up message."""
    svc = NotificationService(mock_whatsapp, mock_telegram)
    await svc.send_lead_whatsapp(phone="+77011234567", lead_id=1)

    mock_whatsapp.send_message.assert_awaited_once()
    call_args = mock_whatsapp.send_message.call_args
    # Verify phone was passed
    all_args = list(call_args[0]) + list(call_args[1].values())
    assert "+77011234567" in all_args
    # Verify message contains follow-up text
    text_arg = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("text", "")
    assert "дозвониться" in text_arg or "заявке" in text_arg


@pytest.mark.asyncio
async def test_send_telegram_alert_queue_overflow(mock_whatsapp, mock_telegram):
    """send_telegram_alert sends queue overflow message."""
    svc = NotificationService(mock_whatsapp, mock_telegram)
    await svc.send_telegram_alert(AlertType.QUEUE_OVERFLOW, lead_count=5, wait_minutes=4)

    mock_telegram.send_alert.assert_awaited_once()
    alert_text = mock_telegram.send_alert.call_args[0][0]
    assert "5" in alert_text
    assert "4" in alert_text


@pytest.mark.asyncio
async def test_send_telegram_alert_sip_failure(mock_whatsapp, mock_telegram):
    """send_telegram_alert sends SIP failure message."""
    svc = NotificationService(mock_whatsapp, mock_telegram)
    await svc.send_telegram_alert(AlertType.SIP_FAILURE)

    mock_telegram.send_alert.assert_awaited_once()
    alert_text = mock_telegram.send_alert.call_args[0][0]
    assert "SIP" in alert_text or "транк" in alert_text.lower()


@pytest.mark.asyncio
async def test_send_telegram_alert_manager_offline(mock_whatsapp, mock_telegram):
    """send_telegram_alert sends manager offline message with manager_id."""
    svc = NotificationService(mock_whatsapp, mock_telegram)
    await svc.send_telegram_alert(AlertType.MANAGER_OFFLINE, manager_id="101", leads_reassigned=3)

    mock_telegram.send_alert.assert_awaited_once()
    alert_text = mock_telegram.send_alert.call_args[0][0]
    assert "101" in alert_text


@pytest.mark.asyncio
async def test_whatsapp_error_is_caught_and_not_raised(mock_whatsapp, mock_telegram):
    """WhatsApp errors are caught and logged, not propagated."""
    mock_whatsapp.send_message = AsyncMock(side_effect=Exception("API Error"))
    svc = NotificationService(mock_whatsapp, mock_telegram)
    # Must NOT raise
    await svc.send_lead_whatsapp(phone="+77011234567", lead_id=1)
