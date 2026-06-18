import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone
from app.services.call_result_service import CallResultService
from app.models.lead import Lead, LeadStatus
from app.models.funnel import FunnelStage
from app.models.call import Call, CallResult, CallDirection
from tests.conftest import patch_default_rules


@pytest.fixture(autouse=True)
def _use_default_rules():
    """CallResultService delegates to the DB-backed engine — serve the default
    funnel ruleset so these tests exercise the built-in behavior."""
    with patch_default_rules():
        yield


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def make_lead(attempt_count=0, status=LeadStatus.IN_PROGRESS, funnel=FunnelStage.R0):
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.attempt_count = attempt_count
    lead.status = status
    lead.funnel_stage = funnel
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


async def _process(mock_db, lead, call):
    svc = CallResultService(mock_db)
    return await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))


@pytest.mark.asyncio
async def test_answered_sets_status_answered(mock_db):
    lead = make_lead(funnel=FunnelStage.R0)
    action = await _process(mock_db, lead, make_call(CallResult.ANSWERED, 120))
    assert lead.status == LeadStatus.ANSWERED
    assert action.schedule_next_call is False


@pytest.mark.asyncio
async def test_new_lead_no_answer_enters_r7(mock_db):
    # First dial of a brand-new lead (R0) gets no answer -> Недозвон 1 (R7).
    lead = make_lead(attempt_count=1, funnel=FunnelStage.R0)
    action = await _process(mock_db, lead, make_call(CallResult.NO_ANSWER))
    assert lead.funnel_stage == FunnelStage.R7
    assert lead.attempt_count == 0  # reset on stage change
    assert action.schedule_next_call is True
    assert action.delay_seconds == 5 * 60


@pytest.mark.asyncio
async def test_r7_touch_reschedules(mock_db):
    lead = make_lead(attempt_count=1, funnel=FunnelStage.R7)
    action = await _process(mock_db, lead, make_call(CallResult.NO_ANSWER))
    assert lead.funnel_stage == FunnelStage.R7  # still R7
    assert action.schedule_next_call is True
    assert action.delay_seconds == 5 * 60
    assert action.send_whatsapp is False


@pytest.mark.asyncio
async def test_r7_exhausted_advances_to_r8_with_whatsapp(mock_db):
    lead = make_lead(attempt_count=3, funnel=FunnelStage.R7)
    action = await _process(mock_db, lead, make_call(CallResult.NO_ANSWER))
    assert lead.funnel_stage == FunnelStage.R8
    assert lead.attempt_count == 0
    assert action.send_whatsapp is True
    assert action.schedule_next_call is True
    assert action.delay_seconds == 3 * 60 * 60


@pytest.mark.asyncio
async def test_r8_exhausted_marks_unavailable(mock_db):
    lead = make_lead(attempt_count=3, funnel=FunnelStage.R8)
    action = await _process(mock_db, lead, make_call(CallResult.NO_ANSWER))
    assert lead.status == LeadStatus.UNAVAILABLE
    assert action.send_whatsapp is True
    assert action.schedule_next_call is False


@pytest.mark.asyncio
async def test_r6_no_show_redials_daily(mock_db):
    lead = make_lead(attempt_count=2, funnel=FunnelStage.R6)
    action = await _process(mock_db, lead, make_call(CallResult.NO_ANSWER))
    assert lead.funnel_stage == FunnelStage.R6  # stays until manager moves to R3
    assert action.schedule_next_call is True
    assert action.delay_seconds == 24 * 60 * 60


@pytest.mark.asyncio
async def test_dropped_retries_60s_no_touch(mock_db):
    lead = make_lead(attempt_count=2, funnel=FunnelStage.R7)
    action = await _process(mock_db, lead, make_call(CallResult.DROPPED, 15))
    assert action.schedule_next_call is True
    assert action.delay_seconds == 60
    assert action.next_attempt == 2          # dropped does not count as a touch
    assert lead.funnel_stage == FunnelStage.R7  # unchanged
