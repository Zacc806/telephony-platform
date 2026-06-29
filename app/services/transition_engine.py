from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum as PyEnum
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call
from app.models.lead import Lead, LeadStatus
from app.models.funnel import FunnelStage
from app.models.transition_log import LeadTransitionLog
from app.models.transition_rule import (
    TransitionRule,
    TriggerType,
    DelayStrategy,
)
from app.services.scheduler import SchedulerService

logger = logging.getLogger(__name__)


class ActionType(PyEnum):
    """Side-effects a rule can request. The caller dispatches these."""
    SCHEDULE_CALL = "schedule_call"
    SEND_WHATSAPP = "send_whatsapp"
    BITRIX_SYNC = "bitrix_sync"


@dataclass
class TransitionAction:
    type: ActionType


@dataclass
class TransitionOutcome:
    """Result of evaluating the ruleset. Pure intent — caller commits/dispatches."""
    matched: bool
    rule_id: int | None
    from_status: LeadStatus
    to_status: LeadStatus | None          # None => status left unchanged
    actions: list[TransitionAction] = field(default_factory=list)
    delay_seconds: int = 0
    next_attempt: int = 0
    from_funnel_stage: FunnelStage | None = None
    to_funnel_stage: FunnelStage | None = None    # None => funnel left unchanged
    log: LeadTransitionLog | None = None

    def has_action(self, action_type: ActionType) -> bool:
        return any(a.type == action_type for a in self.actions)


def _guard_attempt(lead: Lead, increments_attempt: bool | None) -> int:
    """
    The prospective attempt number a rule's guard is compared against. Defaults
    to incrementing unless the rule explicitly opts out (increments_attempt is
    False); None (transient/unset) is treated as the default True.
    """
    if increments_attempt is False:
        return lead.attempt_count
    return lead.attempt_count + 1


def match_rule(
    rules: list[TransitionRule],
    lead: Lead,
    trigger_type: TriggerType,
    call: Call | None = None,
    requested_status: LeadStatus | None = None,
    requested_funnel_stage: FunnelStage | None = None,
) -> TransitionRule | None:
    """
    Pure, DB-free first-match-wins matcher. `rules` must already be ordered by
    (priority, id). Returns the first applicable rule or None.
    """
    for r in rules:
        if r.trigger_type != trigger_type:
            continue
        if r.from_status is not None and r.from_status != lead.status:
            continue
        if (
            r.from_funnel_stage is not None
            and r.from_funnel_stage != lead.funnel_stage
        ):
            continue

        if trigger_type == TriggerType.CALL_RESULT:
            if r.call_result is not None:
                if call is None or r.call_result != call.result:
                    continue
            ga = _guard_attempt(lead, r.increments_attempt)
            if r.attempt_min is not None and ga < r.attempt_min:
                continue
            if r.attempt_max is not None and ga > r.attempt_max:
                continue

        if trigger_type == TriggerType.MANUAL:
            # A manual request may target a status, a funnel stage, or both;
            # every provided target must match the rule's corresponding column.
            if (
                requested_status is not None
                and r.to_status is not None
                and r.to_status != requested_status
            ):
                continue
            if (
                requested_funnel_stage is not None
                and r.to_funnel_stage is not None
                and r.to_funnel_stage != requested_funnel_stage
            ):
                continue

        return r

    return None


class TransitionEngine:
    """
    DB-backed status-transition engine. Loads active rules for an event,
    matches one, mutates lead.status in memory, and returns a TransitionOutcome
    describing the next status, ordered actions, delay and an (unpersisted)
    audit-log row. Does NOT commit or touch Celery — the caller does that.
    """

    def __init__(self, db: AsyncSession):
        self._db = db
        self._scheduler = SchedulerService()

    async def _load_rules(self, trigger_type: TriggerType) -> list[TransitionRule]:
        result = await self._db.execute(
            select(TransitionRule)
            .where(
                TransitionRule.is_active == True,  # noqa: E712
                TransitionRule.trigger_type == trigger_type,
            )
            .order_by(TransitionRule.priority, TransitionRule.id)
        )
        return list(result.scalars().all())

    async def evaluate(
        self,
        *,
        lead: Lead,
        trigger_type: TriggerType,
        now: datetime,
        call: Call | None = None,
        requested_status: LeadStatus | None = None,
        requested_funnel_stage: FunnelStage | None = None,
    ) -> TransitionOutcome:
        from_status = lead.status
        from_funnel = lead.funnel_stage
        rules = await self._load_rules(trigger_type)
        chosen = match_rule(
            rules, lead, trigger_type, call,
            requested_status, requested_funnel_stage,
        )

        if chosen is None:
            logger.warning(
                f"No transition rule matched: lead={lead.id} "
                f"trigger={trigger_type.value} status={from_status.value} "
                f"funnel={from_funnel.value if from_funnel else None} "
                f"result={call.result.value if call and call.result else None}"
            )
            log = LeadTransitionLog(
                lead_id=lead.id,
                from_status=from_status,
                to_status=None,
                from_funnel_stage=from_funnel,
                to_funnel_stage=None,
                trigger_type=trigger_type,
                rule_id=None,
                call_id=call.id if call else None,
                details={"matched": False},
            )
            return TransitionOutcome(
                matched=False,
                rule_id=None,
                from_status=from_status,
                to_status=None,
                actions=[],
                delay_seconds=0,
                next_attempt=lead.attempt_count,
                from_funnel_stage=from_funnel,
                to_funnel_stage=None,
                log=log,
            )

        guard_attempt = _guard_attempt(lead, chosen.increments_attempt)

        if chosen.delay_strategy == DelayStrategy.REGIMEN:
            schedule = self._scheduler.next_call_time(attempt=guard_attempt, now=now)
            delay_seconds = schedule.delay_seconds
        elif chosen.delay_strategy == DelayStrategy.FIXED:
            delay_seconds = chosen.fixed_delay_seconds
        else:
            delay_seconds = 0

        if chosen.to_status is not None:
            lead.status = chosen.to_status

        # Moving to a new funnel stage resets the per-stage touch counter so
        # multi-touch regimens (R7/R8: 3 touches) count from zero each stage.
        stage_changed = (
            chosen.to_funnel_stage is not None
            and chosen.to_funnel_stage != from_funnel
        )
        if chosen.to_funnel_stage is not None:
            lead.funnel_stage = chosen.to_funnel_stage
        if stage_changed:
            lead.attempt_count = 0

        actions = [
            TransitionAction(type=ActionType(spec["type"]))
            for spec in (chosen.actions or [])
        ]

        log = LeadTransitionLog(
            lead_id=lead.id,
            from_status=from_status,
            to_status=chosen.to_status,
            from_funnel_stage=from_funnel,
            to_funnel_stage=chosen.to_funnel_stage,
            trigger_type=trigger_type,
            rule_id=chosen.id,
            call_id=call.id if call else None,
            details={
                "matched": True,
                "matched_rule_name": chosen.name,
                "call_result": call.result.value if call and call.result else None,
                "guard_attempt": guard_attempt,
                "delay_seconds": delay_seconds,
                "stage_changed": stage_changed,
                "actions": [a.type.value for a in actions],
            },
        )

        return TransitionOutcome(
            matched=True,
            rule_id=chosen.id,
            from_status=from_status,
            to_status=chosen.to_status,
            actions=actions,
            delay_seconds=delay_seconds,
            next_attempt=guard_attempt,
            from_funnel_stage=from_funnel,
            to_funnel_stage=chosen.to_funnel_stage,
            log=log,
        )
