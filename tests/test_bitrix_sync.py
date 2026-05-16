import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone
from app.services.bitrix_sync_service import BitrixSyncService
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult, CallDirection
from app.clients.bitrix import CALL_STATUS_ANSWERED, CALL_STATUS_NO_ANSWER


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


@pytest.fixture
def mock_bitrix():
    client = MagicMock()
    client.register_call = AsyncMock(return_value="bitrix_call_001")
    client.finish_call = AsyncMock(return_value={"ID": "100"})
    client.attach_recording = AsyncMock(return_value={"ID": "100"})
    client.update_lead = AsyncMock(return_value=True)
    client.create_lead = AsyncMock(return_value="555")
    return client


def make_lead(bitrix_id: str | None = "100") -> Lead:
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.name = "Иван"
    lead.source = "instagram"
    lead.source_number = None
    lead.bitrix_id = bitrix_id
    lead.status = LeadStatus.IN_PROGRESS
    return lead


def make_call(result=CallResult.ANSWERED, duration=120) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    call.duration_seconds = duration
    call.manager_id = "101"
    call.recording_path = None
    return call


@pytest.mark.asyncio
async def test_sync_call_start_registers_in_bitrix(mock_db, mock_bitrix):
    """sync_call_start registers outbound call in Bitrix and returns call_id."""
    lead = make_lead("100")
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    bitrix_call_id = await svc.sync_call_start(lead=lead, manager_extension="101")

    assert bitrix_call_id == "bitrix_call_001"
    mock_bitrix.register_call.assert_awaited_once_with(
        user_id="1",
        phone="77011234567",
        crm_entity_id="100",
    )


@pytest.mark.asyncio
async def test_sync_call_start_skips_if_no_bitrix_id(mock_db, mock_bitrix):
    """sync_call_start returns None and skips if lead has no Bitrix ID."""
    lead = make_lead(bitrix_id=None)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    result = await svc.sync_call_start(lead=lead, manager_extension="101")

    assert result is None
    mock_bitrix.register_call.assert_not_called()


@pytest.mark.asyncio
async def test_sync_call_finish_answered(mock_db, mock_bitrix):
    """sync_call_finish with ANSWERED sends status 200 to Bitrix."""
    call = make_call(result=CallResult.ANSWERED, duration=95)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.sync_call_finish(bitrix_call_id="call_001", call=call)

    mock_bitrix.finish_call.assert_awaited_once_with(
        call_id="call_001",
        user_id="1",
        duration=95,
        status_code=CALL_STATUS_ANSWERED,
    )


@pytest.mark.asyncio
async def test_sync_call_finish_no_answer(mock_db, mock_bitrix):
    """sync_call_finish with NO_ANSWER sends status 304 to Bitrix."""
    call = make_call(result=CallResult.NO_ANSWER, duration=0)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.sync_call_finish(bitrix_call_id="call_002", call=call)

    mock_bitrix.finish_call.assert_awaited_once_with(
        call_id="call_002",
        user_id="1",
        duration=0,
        status_code=CALL_STATUS_NO_ANSWER,
    )


@pytest.mark.asyncio
async def test_push_lead_creates_if_no_bitrix_id(mock_db, mock_bitrix):
    """push_lead_to_bitrix creates new Bitrix lead when bitrix_id is absent."""
    lead = make_lead(bitrix_id=None)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.push_lead_to_bitrix(lead)

    mock_bitrix.create_lead.assert_awaited_once()
    assert lead.bitrix_id == "555"


@pytest.mark.asyncio
async def test_push_lead_updates_if_id_exists(mock_db, mock_bitrix):
    """push_lead_to_bitrix updates existing lead when bitrix_id is present."""
    lead = make_lead(bitrix_id="100")
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.push_lead_to_bitrix(lead)

    mock_bitrix.update_lead.assert_awaited_once()
    mock_bitrix.create_lead.assert_not_called()
