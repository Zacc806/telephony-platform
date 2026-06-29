import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone

from app.services.transition_engine import TransitionEngine, ActionType, match_rule
from app.models.lead import Lead, LeadStatus
from app.models.funnel import FunnelStage
from app.models.call import Call, CallResult, CallDirection
from app.models.transition_rule import TransitionRule, TriggerType
from tests.conftest import build_default_rules

NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def make_lead(attempt_count=0, status=LeadStatus.IN_PROGRESS, funnel=FunnelStage.R0) -> Lead:
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.attempt_count = attempt_count
    lead.status = status
    lead.funnel_stage = funnel
    return lead


def make_call(result: CallResult) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    return call


def engine_with(rules: list[TransitionRule]) -> TransitionEngine:
    eng = TransitionEngine(MagicMock())

    async def _load(trigger_type):
        return [r for r in rules if r.trigger_type == trigger_type]

    eng._load_rules = _load  # type: ignore[assignment]
    return eng


# ── pure match_rule ─────────────────────────────────────────────────────────

def test_match_rule_filters_on_funnel_stage():
    r = TransitionRule(
        name="r7", trigger_type=TriggerType.CALL_RESULT,
        from_funnel_stage=FunnelStage.R7, call_result=CallResult.NO_ANSWER,
        to_funnel_stage=FunnelStage.R8, increments_attempt=False,
    )
    r.id = 1
    lead_r0 = make_lead(funnel=FunnelStage.R0)
    lead_r7 = make_lead(funnel=FunnelStage.R7)
    call = make_call(CallResult.NO_ANSWER)
    assert match_rule([r], lead_r0, TriggerType.CALL_RESULT, call=call) is None
    assert match_rule([r], lead_r7, TriggerType.CALL_RESULT, call=call) is r


def test_match_rule_no_match_returns_none():
    assert match_rule([], make_lead(), TriggerType.CALL_RESULT,
                      call=make_call(CallResult.NO_ANSWER)) is None


# ── engine over the default funnel ruleset ───────────────────────────────────

@pytest.fixture
def eng():
    return engine_with(build_default_rules())


@pytest.mark.asyncio
async def test_answered_short_circuits(eng):
    lead = make_lead(funnel=FunnelStage.R7)
    out = await eng.evaluate(lead=lead, trigger_type=TriggerType.CALL_RESULT,
                             now=NOW, call=make_call(CallResult.ANSWERED))
    assert lead.status == LeadStatus.ANSWERED
    assert not out.has_action(ActionType.SCHEDULE_CALL)


@pytest.mark.asyncio
async def test_r0_no_answer_enters_r7_and_resets_attempts(eng):
    lead = make_lead(attempt_count=1, funnel=FunnelStage.R0)
    out = await eng.evaluate(lead=lead, trigger_type=TriggerType.CALL_RESULT,
                             now=NOW, call=make_call(CallResult.NO_ANSWER))
    assert lead.funnel_stage == FunnelStage.R7
    assert lead.attempt_count == 0
    assert out.to_funnel_stage == FunnelStage.R7
    assert out.delay_seconds == 5 * 60


@pytest.mark.asyncio
async def test_full_no_answer_walk_r0_to_unavailable(eng):
    """Walk a lead through the whole no-answer regimen: R0 -> R7(x3) -> R8(x3) -> unavailable."""
    lead = make_lead(attempt_count=0, funnel=FunnelStage.R0)

    def dial_then_result(result=CallResult.NO_ANSWER):
        # execute_call increments attempt_count before the result webhook fires.
        lead.attempt_count += 1
        return result

    async def step():
        return await eng.evaluate(
            lead=lead, trigger_type=TriggerType.CALL_RESULT,
            now=NOW, call=make_call(dial_then_result()),
        )

    # R0 first dial -> R7
    await step()
    assert lead.funnel_stage == FunnelStage.R7 and lead.attempt_count == 0
    # R7 touches 1, 2 (stay), 3 -> R8 + whatsapp
    await step()  # touch 1
    await step()  # touch 2
    assert lead.funnel_stage == FunnelStage.R7
    out = await step()  # touch 3 -> R8
    assert lead.funnel_stage == FunnelStage.R8 and lead.attempt_count == 0
    assert out.has_action(ActionType.SEND_WHATSAPP)
    # R8 touches 1, 2 (stay), 3 -> unavailable + final whatsapp
    await step()  # touch 1
    await step()  # touch 2
    out = await step()  # touch 3 -> exhausted
    assert lead.status == LeadStatus.UNAVAILABLE
    assert out.has_action(ActionType.SEND_WHATSAPP)
    assert not out.has_action(ActionType.SCHEDULE_CALL)


@pytest.mark.asyncio
async def test_dropped_does_not_advance_funnel(eng):
    lead = make_lead(attempt_count=2, funnel=FunnelStage.R7)
    out = await eng.evaluate(lead=lead, trigger_type=TriggerType.CALL_RESULT,
                             now=NOW, call=make_call(CallResult.DROPPED))
    assert lead.funnel_stage == FunnelStage.R7
    assert lead.attempt_count == 2  # unchanged
    assert out.delay_seconds == 60
    assert out.to_funnel_stage is None


@pytest.mark.asyncio
async def test_no_match_unmatched_log(eng):
    # No CALL_RESULT rule covers funnel R3, so a no-answer there does not match.
    lead = make_lead(attempt_count=1, funnel=FunnelStage.R3)
    out = await eng.evaluate(lead=lead, trigger_type=TriggerType.CALL_RESULT,
                             now=NOW, call=make_call(CallResult.NO_ANSWER))
    assert out.matched is False
    assert out.log.details["matched"] is False


@pytest.mark.asyncio
async def test_log_records_funnel_transition(eng):
    lead = make_lead(attempt_count=1, funnel=FunnelStage.R0)
    out = await eng.evaluate(lead=lead, trigger_type=TriggerType.CALL_RESULT,
                             now=NOW, call=make_call(CallResult.NO_ANSWER))
    log = out.log
    assert log.from_funnel_stage == FunnelStage.R0
    assert log.to_funnel_stage == FunnelStage.R7
    assert log.details["matched_rule_name"] == "enter-r7-no_answer"
    assert log.details["stage_changed"] is True
