import pytest
from unittest.mock import ANY, AsyncMock, MagicMock, patch


@pytest.mark.asyncio
async def test_execute_call_invokes_ami():
    """execute_call calls ami.originate_call for a callable lead."""
    mock_lead = MagicMock()
    mock_lead.id = 1
    mock_lead.phone = "77011234567"
    mock_lead.status.value = "in_progress"
    mock_lead.attempt_count = 0

    with patch("app.tasks.call_tasks.AsyncSessionLocal") as mock_session_cls, \
         patch("app.tasks.call_tasks.AmiService") as mock_ami_cls, \
         patch("app.tasks.call_tasks.LeadService") as mock_lead_svc_cls, \
         patch("app.tasks.call_tasks.ami_module") as mock_ami_module:

        # make ami_module.manager non-None so connect_ami is not called
        mock_ami_module.manager = MagicMock()

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)
        mock_session.add = MagicMock()  # AsyncSession.add is sync
        mock_session_cls.return_value = mock_session

        mock_lead_svc = mock_lead_svc_cls.return_value
        mock_lead_svc.get_lead = AsyncMock(return_value=mock_lead)
        mock_lead_svc.increment_attempt = AsyncMock(return_value=mock_lead)

        mock_ami = MagicMock()
        mock_ami.originate_call = AsyncMock(return_value={"Response": "Success"})
        mock_ami_cls.return_value = mock_ami

        from app.tasks.call_tasks import execute_call
        await execute_call(lead_id=1, manager_extension="101")

    # A correlation token is generated per call and handed to the dialplan.
    mock_ami.originate_call.assert_awaited_once_with(
        phone="77011234567",
        manager_extension="101",
        lead_id=1,
        call_token=ANY,
    )
    # The outbound Call row is created (keyed by that token) before originating.
    mock_session.add.assert_called_once()


@pytest.mark.asyncio
async def test_execute_call_skips_rejected_lead():
    """execute_call does not call AMI for leads in non-callable status."""
    mock_lead = MagicMock()
    mock_lead.id = 1
    mock_lead.phone = "77011234567"
    mock_lead.status.value = "rejected"

    with patch("app.tasks.call_tasks.AsyncSessionLocal") as mock_session_cls, \
         patch("app.tasks.call_tasks.AmiService") as mock_ami_cls, \
         patch("app.tasks.call_tasks.LeadService") as mock_lead_svc_cls:

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)
        mock_session_cls.return_value = mock_session

        mock_lead_svc = mock_lead_svc_cls.return_value
        mock_lead_svc.get_lead = AsyncMock(return_value=mock_lead)
        mock_ami_cls.return_value = MagicMock()

        from app.tasks.call_tasks import execute_call
        await execute_call(lead_id=1, manager_extension="101")

    mock_ami_cls.return_value.originate_call.assert_not_called()


@pytest.mark.asyncio
async def test_send_whatsapp_notification_calls_service():
    """send_whatsapp_notification calls NotificationService.send_lead_whatsapp."""
    with patch("app.clients.whatsapp.WhatsAppClient") as MockWA, \
         patch("app.clients.telegram.TelegramClient") as MockTG, \
         patch("app.services.notification_service.NotificationService") as MockSvc:

        mock_svc = MockSvc.return_value
        mock_svc.send_lead_whatsapp = AsyncMock()
        MockWA.return_value.close = AsyncMock()
        MockTG.return_value.close = AsyncMock()

        from app.tasks.notification_tasks import send_whatsapp_notification
        await send_whatsapp_notification(lead_id=1, phone="77011234567")

    mock_svc.send_lead_whatsapp.assert_awaited_once_with(
        phone="77011234567", lead_id=1
    )
