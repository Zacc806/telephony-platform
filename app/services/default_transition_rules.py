"""
The default status-transition ruleset modeling the real-estate sales funnel
(Воронка АТС, Р0–Р13). Single source of truth: used by
scripts/seed_transition_rules.py to seed the DB and by tests.

Scope: these are the rules the engine EVALUATES on a completed call
(trigger_type=CALL_RESULT). They drive the automated no-answer regimen
(R0 → R7 → R8), the daily no-show recurrence (R6), dropped retries, and the
answered short-circuit. Manual funnel moves (manager qualifies → R2, books a
meeting → R3, marks no-show → R6, asks callback → R1/R9, etc.) are performed
via the leads API (PATCH /leads/{id}/status with funnel_stage + scheduled_at),
which records its own audit-log entry and lets the router schedule the planned
call. SCAN (NEW/SCHEDULED → IN_PROGRESS) and REACTIVATION are also recorded
directly as audit entries.

INFERRED VALUES (the CSV specifies "3 touches", "during the day", "every day"
but not exact intervals — adjust live via the API):
  - R7 touch interval: 5 minutes (3 touches "сразу")
  - R8 touch interval: 3 hours   (3 touches "в течение дня")
  - R6 no-show recurrence: 24 hours ("каждый день")
  - dropped-call retry: 60 seconds
Working-hours deferral (09:00–20:00 Almaty) is NOT applied to these fixed
delays in v1; the SchedulerService regimen (still available) is the place that
handles that and can be wired in per rule later.
"""
from __future__ import annotations

from app.schemas.transition_rule import TransitionRuleCreate
from app.models.lead import LeadStatus
from app.models.call import CallResult
from app.models.funnel import FunnelStage
from app.models.transition_rule import TriggerType, DelayStrategy

SCHEDULE_CALL = [{"type": "schedule_call"}]
SEND_WHATSAPP = [{"type": "send_whatsapp"}]
BITRIX_SYNC = [{"type": "bitrix_sync"}]
WHATSAPP_THEN_CALL = [{"type": "send_whatsapp"}, {"type": "schedule_call"}]

# No-answer-equivalent call results that advance the funnel.
NO_ANSWER_RESULTS = [CallResult.NO_ANSWER, CallResult.BUSY, CallResult.FAILED]

# Inferred timings (seconds).
R7_TOUCH_DELAY = 5 * 60
R8_TOUCH_DELAY = 3 * 60 * 60
R6_DAILY_DELAY = 24 * 60 * 60
DROPPED_DELAY = 60
TOUCHES_PER_STAGE = 3  # R7 and R8 each do 3 touches before WhatsApp / next stage


def default_rules() -> list[TransitionRuleCreate]:
    rules: list[TransitionRuleCreate] = [
        # Answered short-circuits the whole funnel regardless of stage.
        TransitionRuleCreate(
            name="answered",
            trigger_type=TriggerType.CALL_RESULT,
            call_result=CallResult.ANSWERED,
            to_status=LeadStatus.ANSWERED,
            actions=BITRIX_SYNC,
            delay_strategy=DelayStrategy.NONE,
            priority=10,
            description="Call connected — operator took over; funnel set manually.",
        ),
        # Dropped call: retry, do not count as a touch, leave stage/status as-is.
        TransitionRuleCreate(
            name="dropped-retry",
            trigger_type=TriggerType.CALL_RESULT,
            call_result=CallResult.DROPPED,
            to_status=None,
            to_funnel_stage=None,
            actions=SCHEDULE_CALL,
            delay_strategy=DelayStrategy.FIXED,
            fixed_delay_seconds=DROPPED_DELAY,
            increments_attempt=False,
            priority=5,
            description="Dropped call — retry in 60s, not counted as a touch.",
        ),
    ]

    # No-answer regimen, per (no-answer-equivalent) result. increments_attempt is
    # False so the guard counts touches already made in the CURRENT funnel stage
    # (attempt_count resets when the engine moves the lead to a new stage).
    for result in NO_ANSWER_RESULTS:
        r = result.value
        rules.extend([
            # R0 first dial got no answer -> enter no-answer round 1 (R7).
            TransitionRuleCreate(
                name=f"enter-r7-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R0,
                call_result=result,
                to_funnel_stage=FunnelStage.R7,
                to_status=LeadStatus.IN_PROGRESS,
                actions=SCHEDULE_CALL,
                delay_strategy=DelayStrategy.FIXED,
                fixed_delay_seconds=R7_TOUCH_DELAY,
                increments_attempt=False,
                priority=20,
                description=f"{r} on new lead -> Недозвон 1 (R7).",
            ),
            # R7 touches 1–2: keep dialing every 5 min.
            TransitionRuleCreate(
                name=f"r7-touch-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R7,
                call_result=result,
                attempt_min=1,
                attempt_max=TOUCHES_PER_STAGE - 1,
                to_funnel_stage=None,
                to_status=None,
                actions=SCHEDULE_CALL,
                delay_strategy=DelayStrategy.FIXED,
                fixed_delay_seconds=R7_TOUCH_DELAY,
                increments_attempt=False,
                priority=20,
                description=f"{r} in R7 — next of 3 quick touches.",
            ),
            # R7 touch 3 done: WhatsApp, advance to no-answer round 2 (R8).
            TransitionRuleCreate(
                name=f"r7-to-r8-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R7,
                call_result=result,
                attempt_min=TOUCHES_PER_STAGE,
                attempt_max=None,
                to_funnel_stage=FunnelStage.R8,
                to_status=LeadStatus.IN_PROGRESS,
                actions=WHATSAPP_THEN_CALL,
                delay_strategy=DelayStrategy.FIXED,
                fixed_delay_seconds=R8_TOUCH_DELAY,
                increments_attempt=False,
                priority=20,
                description=f"{r} — R7 exhausted: WhatsApp + advance to Недозвон 2 (R8).",
            ),
            # R8 touches 1–2: keep dialing across the day.
            TransitionRuleCreate(
                name=f"r8-touch-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R8,
                call_result=result,
                attempt_min=1,
                attempt_max=TOUCHES_PER_STAGE - 1,
                to_funnel_stage=None,
                to_status=None,
                actions=SCHEDULE_CALL,
                delay_strategy=DelayStrategy.FIXED,
                fixed_delay_seconds=R8_TOUCH_DELAY,
                increments_attempt=False,
                priority=20,
                description=f"{r} in R8 — next of 3 day-spread touches.",
            ),
            # R8 touch 3 done: final WhatsApp, give up (UNAVAILABLE).
            TransitionRuleCreate(
                name=f"r8-exhaust-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R8,
                call_result=result,
                attempt_min=TOUCHES_PER_STAGE,
                attempt_max=None,
                to_funnel_stage=None,
                to_status=LeadStatus.UNAVAILABLE,
                actions=SEND_WHATSAPP,
                delay_strategy=DelayStrategy.NONE,
                increments_attempt=False,
                priority=20,
                description=f"{r} — R8 exhausted: final WhatsApp, mark unavailable.",
            ),
            # R6 no-show: re-dial every day until a manager moves the lead to R3.
            TransitionRuleCreate(
                name=f"r6-daily-{r}",
                trigger_type=TriggerType.CALL_RESULT,
                from_funnel_stage=FunnelStage.R6,
                call_result=result,
                to_funnel_stage=None,
                to_status=None,
                actions=SCHEDULE_CALL,
                delay_strategy=DelayStrategy.FIXED,
                fixed_delay_seconds=R6_DAILY_DELAY,
                increments_attempt=False,
                priority=20,
                description=f"{r} in R6 (no-show) — re-dial daily until status changes.",
            ),
        ])

    return rules
