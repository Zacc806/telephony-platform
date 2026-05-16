import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from app.services.ami import AmiService


@pytest.mark.asyncio
async def test_originate_call_success():
    """Outbound call is initiated via AMI."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})

    service = AmiService(mock_manager)
    result = await service.originate_call(
        phone="77011234567",
        manager_extension="101",
        lead_id=42
    )
    assert result["Response"] == "Success"
    mock_manager.send_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_originate_call_normalizes_10_digit_phone():
    """10-digit phone is padded to 7XXXXXXXXXX."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})

    service = AmiService(mock_manager)
    await service.originate_call(
        phone="7011234567",  # 10 digits — missing leading 7
        manager_extension="101",
        lead_id=1
    )
    call_args = mock_manager.send_action.call_args[0][0]
    # CallerID or Variable should contain the normalized number
    action_str = str(call_args)
    assert "77011234567" in action_str


@pytest.mark.asyncio
async def test_originate_call_normalizes_8_prefix():
    """Phone starting with 8 (Russian format) is converted to 7XXXXXXXXXX."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})

    service = AmiService(mock_manager)
    await service.originate_call(
        phone="87011234567",  # Russian 8 prefix
        manager_extension="101",
        lead_id=1
    )
    call_args = mock_manager.send_action.call_args[0][0]
    action_str = str(call_args)
    assert "77011234567" in action_str


@pytest.mark.asyncio
async def test_hangup_call():
    """Active call is terminated by channel ID."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})

    service = AmiService(mock_manager)
    result = await service.hangup("SIP/manager_101-00000001")

    assert result["Response"] == "Success"
    call_args = mock_manager.send_action.call_args[0][0]
    assert call_args["Action"] == "Hangup"
    assert call_args["Channel"] == "SIP/manager_101-00000001"


@pytest.mark.asyncio
async def test_get_queue_status():
    """Queue status is returned from AMI."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Queue": "managers", "Members": 3})

    service = AmiService(mock_manager)
    result = await service.get_queue_status("managers")

    call_args = mock_manager.send_action.call_args[0][0]
    assert call_args["Action"] == "QueueStatus"
    assert call_args["Queue"] == "managers"


@pytest.mark.asyncio
async def test_originate_call_normalizes_e164():
    """+7XXXXXXXXXX E.164 format is handled correctly."""
    mock_manager = MagicMock()
    mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})
    service = AmiService(mock_manager)
    await service.originate_call(phone="+77011234567", manager_extension="101", lead_id=1)
    call_args = mock_manager.send_action.call_args[0][0]
    assert "77011234567" in str(call_args)


@pytest.mark.asyncio
async def test_originate_call_invalid_phone_raises():
    """Invalid phone number raises ValueError."""
    mock_manager = MagicMock()
    service = AmiService(mock_manager)
    with pytest.raises(ValueError, match="Invalid phone number"):
        await service.originate_call(phone="123", manager_extension="101", lead_id=1)
