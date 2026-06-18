from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.transition_rule import TriggerType
from app.schemas.transition_rule import (
    TransitionRuleCreate,
    TransitionRuleResponse,
    TransitionRuleUpdate,
    TransitionLogResponse,
)
from app.services.transition_rule_service import TransitionRuleService

router = APIRouter(prefix="/transition-rules", tags=["transition-rules"])


@router.post("/", response_model=TransitionRuleResponse, status_code=201)
async def create_rule(data: TransitionRuleCreate, db: AsyncSession = Depends(get_db)):
    """Create a new status-transition rule."""
    svc = TransitionRuleService(db)
    try:
        return await svc.create(data)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/", response_model=list[TransitionRuleResponse])
async def list_rules(
    active_only: bool = False,
    trigger_type: TriggerType | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List transition rules, ordered by priority. Filter by active/trigger."""
    svc = TransitionRuleService(db)
    return await svc.list_rules(active_only=active_only, trigger_type=trigger_type)


@router.get("/audit-log", response_model=list[TransitionLogResponse])
async def list_audit_log(
    lead_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List lead transition audit-log entries, newest first."""
    svc = TransitionRuleService(db)
    return await svc.list_log(lead_id=lead_id, limit=limit, offset=offset)


@router.get("/{rule_id}", response_model=TransitionRuleResponse)
async def get_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    svc = TransitionRuleService(db)
    rule = await svc.get(rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Transition rule not found")
    return rule


@router.patch("/{rule_id}", response_model=TransitionRuleResponse)
async def update_rule(
    rule_id: int, data: TransitionRuleUpdate, db: AsyncSession = Depends(get_db)
):
    """Update any rule field (guards, actions, priority, is_active, ...)."""
    svc = TransitionRuleService(db)
    rule = await svc.update(rule_id, data)
    if not rule:
        raise HTTPException(status_code=404, detail="Transition rule not found")
    return rule


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(rule_id: int, db: AsyncSession = Depends(get_db)):
    svc = TransitionRuleService(db)
    deleted = await svc.delete(rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Transition rule not found")
