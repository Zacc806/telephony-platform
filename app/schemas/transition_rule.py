from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, model_validator

from app.models.lead import LeadStatus
from app.models.call import CallResult
from app.models.funnel import FunnelStage
from app.models.transition_rule import TriggerType, DelayStrategy
from app.services.transition_engine import ActionType


def _validate_actions(actions: list[dict]) -> list[dict]:
    for spec in actions:
        if "type" not in spec:
            raise ValueError("each action requires a 'type' field")
        try:
            ActionType(spec["type"])
        except ValueError:
            valid = ", ".join(a.value for a in ActionType)
            raise ValueError(
                f"unknown action type {spec['type']!r}; valid: {valid}"
            )
    return actions


class TransitionRuleCreate(BaseModel):
    name: str
    trigger_type: TriggerType
    from_status: LeadStatus | None = None
    from_funnel_stage: FunnelStage | None = None
    call_result: CallResult | None = None
    attempt_min: int | None = None
    attempt_max: int | None = None
    to_status: LeadStatus | None = None
    to_funnel_stage: FunnelStage | None = None
    actions: list[dict] = []
    delay_strategy: DelayStrategy = DelayStrategy.NONE
    fixed_delay_seconds: int = 0
    increments_attempt: bool = True
    priority: int = 100
    is_active: bool = True
    description: str | None = None

    @model_validator(mode="after")
    def _check(self):
        _validate_actions(self.actions)
        if (
            self.attempt_min is not None
            and self.attempt_max is not None
            and self.attempt_min > self.attempt_max
        ):
            raise ValueError("attempt_min must be <= attempt_max")
        if self.delay_strategy == DelayStrategy.FIXED and self.fixed_delay_seconds < 0:
            raise ValueError("fixed_delay_seconds must be >= 0")
        return self


class TransitionRuleUpdate(BaseModel):
    trigger_type: TriggerType | None = None
    from_status: LeadStatus | None = None
    from_funnel_stage: FunnelStage | None = None
    call_result: CallResult | None = None
    attempt_min: int | None = None
    attempt_max: int | None = None
    to_status: LeadStatus | None = None
    to_funnel_stage: FunnelStage | None = None
    actions: list[dict] | None = None
    delay_strategy: DelayStrategy | None = None
    fixed_delay_seconds: int | None = None
    increments_attempt: bool | None = None
    priority: int | None = None
    is_active: bool | None = None
    description: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.actions is not None:
            _validate_actions(self.actions)
        return self


class TransitionRuleResponse(BaseModel):
    id: int
    name: str
    trigger_type: TriggerType
    from_status: LeadStatus | None
    from_funnel_stage: FunnelStage | None
    call_result: CallResult | None
    attempt_min: int | None
    attempt_max: int | None
    to_status: LeadStatus | None
    to_funnel_stage: FunnelStage | None
    actions: list
    delay_strategy: DelayStrategy
    fixed_delay_seconds: int
    increments_attempt: bool
    priority: int
    is_active: bool
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransitionLogResponse(BaseModel):
    id: int
    lead_id: int
    from_status: LeadStatus | None
    to_status: LeadStatus | None
    from_funnel_stage: FunnelStage | None
    to_funnel_stage: FunnelStage | None
    trigger_type: TriggerType
    rule_id: int | None
    call_id: int | None
    details: dict | None
    created_at: datetime

    model_config = {"from_attributes": True}
