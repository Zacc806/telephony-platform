import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone
from app.services.call_result_service import CallResultService
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult, CallDirection


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def make_lead(attempt_count: int = 1, status=LeadStatus.IN_PROGRESS) -> Lead:
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.attempt_count = attempt_count
    lead.status = status
    lead.scheduled_at = None
    return lead


def make_call(result: CallResult, duration: int = 0) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    call.duration_seconds = duration
    return call


@pytest.mark.asyncio
async def test_answered_call_sets_status_answered(mock_db):
    lead = make_lead()
    call = make_call(CallResult.ANSWERED, duration=120)
    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))
    assert lead.status == LeadStatus.ANSWERED
    assert action.schedule_next_call is False


@pytest.mark.asyncio
async def test_no_answer_attempt_1_schedules_attempt_2(mock_db):
    lead = make_lead(attempt_count=1)
    call = make_call(CallResult.NO_ANSWER)
    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))
    assert action.schedule_next_call is True
    assert action.next_attempt == 2
    assert action.delay_seconds == 20 * 60


@pytest.mark.asyncio
async def test_no_answer_attempt_6_sends_whatsapp(mock_db):
    lead = make_lead(attempt_count=6)
    call = make_call(CallResult.NO_ANSWER)
    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))
    assert action.schedule_next_call is False
    assert action.send_whatsapp is True


@pytest.mark.asyncio
async def test_no_answer_attempt_7_sets_unavailable(mock_db):
    lead = make_lead(attempt_count=7)
    call = make_call(CallResult.NO_ANSWER)
    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))
    assert action.schedule_next_call is False
    assert action.send_whatsapp is False
    assert lead.status == LeadStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_dropped_call_schedules_retry_in_60s(mock_db):
    lead = make_lead(attempt_count=2)
    call = make_call(CallResult.DROPPED, duration=15)
    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))
    assert action.schedule_next_call is True
    assert action.delay_seconds == 60
    assert action.next_attempt == 2  # dropped does not count as attempt
