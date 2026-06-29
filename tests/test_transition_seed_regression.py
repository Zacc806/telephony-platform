"""
Seed integrity + parity checks for the default funnel ruleset.
- NO_ANSWER / BUSY / FAILED must behave identically at every funnel stage.
- Rule names are unique and action types are valid.
"""
import pytest
from unittest.mock import MagicMock
from datetime import datetime, timezone

from app.services.transition_engine import TransitionEngine, ActionType
from app.services.default_transition_rules import default_rules
from app.models.lead import Lead, LeadStatus
from app.models.funnel import FunnelStage
from app.models.call import Call, CallResult, CallDirection
from app.models.transition_rule import TriggerType
from tests.conftest import build_default_rules

NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
NO_ANSWER_RESULTS = [CallResult.NO_ANSWER, CallResult.BUSY, CallResult.FAILED]


def engine() -> TransitionEngine:
    rules = build_default_rules()
    eng = TransitionEngine(MagicMock())

    async def _load(trigger_type):
        return [r for r in rules if r.trigger_type == trigger_type]

    eng._load_rules = _load  # type: ignore[assignment]
    return eng


def make_lead(attempt_count, funnel) -> Lead:
    lead = Lead()
    lead.id = 1
    lead.attempt_count = attempt_count
    lead.status = LeadStatus.IN_PROGRESS
    lead.funnel_stage = funnel
    return lead


def make_call(result) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    return call


def test_seed_names_unique_and_actions_valid():
    rules = default_rules()
    names = [r.name for r in rules]
    assert len(names) == len(set(names)), "duplicate rule names in seed"
    valid = {a.value for a in ActionType}
    for r in rules:
        for action in r.actions:
            assert action["type"] in valid


@pytest.mark.parametrize("funnel,attempt", [
    (FunnelStage.R0, 1),
    (FunnelStage.R7, 1),
    (FunnelStage.R7, 3),
    (FunnelStage.R8, 1),
    (FunnelStage.R8, 3),
    (FunnelStage.R6, 2),
])
@pytest.mark.asyncio
async def test_no_answer_results_are_equivalent(funnel, attempt):
    """NO_ANSWER, BUSY and FAILED produce the same outcome at each stage."""
    outcomes = []
    for result in NO_ANSWER_RESULTS:
        lead = make_lead(attempt, funnel)
        out = await engine().evaluate(
            lead=lead, trigger_type=TriggerType.CALL_RESULT,
            now=NOW, call=make_call(result),
        )
        outcomes.append((
            lead.status,
            lead.funnel_stage,
            out.has_action(ActionType.SCHEDULE_CALL),
            out.has_action(ActionType.SEND_WHATSAPP),
            out.delay_seconds,
        ))
    assert all(o == outcomes[0] for o in outcomes), outcomes
