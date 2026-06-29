from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.transition_rule import TransitionRule, TriggerType
from app.models.transition_log import LeadTransitionLog
from app.schemas.transition_rule import (
    TransitionRuleCreate,
    TransitionRuleUpdate,
)
import logging

logger = logging.getLogger(__name__)


class TransitionRuleService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def create(self, data: TransitionRuleCreate) -> TransitionRule:
        """Create a rule. Raises ValueError if the name already exists."""
        existing = await self.get_by_name(data.name)
        if existing:
            raise ValueError(
                f"TransitionRule {data.name!r} already exists (id={existing.id})"
            )
        rule = TransitionRule(**data.model_dump())
        self._db.add(rule)
        await self._db.commit()
        await self._db.refresh(rule)
        logger.info(f"TransitionRule created: {rule.name} (id={rule.id})")
        return rule

    async def get(self, rule_id: int) -> TransitionRule | None:
        result = await self._db.execute(
            select(TransitionRule).where(TransitionRule.id == rule_id)
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> TransitionRule | None:
        result = await self._db.execute(
            select(TransitionRule).where(TransitionRule.name == name)
        )
        return result.scalar_one_or_none()

    async def list_rules(
        self,
        active_only: bool = False,
        trigger_type: TriggerType | None = None,
    ) -> list[TransitionRule]:
        stmt = select(TransitionRule)
        if active_only:
            stmt = stmt.where(TransitionRule.is_active == True)  # noqa: E712
        if trigger_type is not None:
            stmt = stmt.where(TransitionRule.trigger_type == trigger_type)
        stmt = stmt.order_by(TransitionRule.priority, TransitionRule.id)
        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def update(
        self, rule_id: int, data: TransitionRuleUpdate
    ) -> TransitionRule | None:
        rule = await self.get(rule_id)
        if not rule:
            return None
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(rule, field, value)
        await self._db.commit()
        await self._db.refresh(rule)
        return rule

    async def delete(self, rule_id: int) -> bool:
        rule = await self.get(rule_id)
        if not rule:
            return False
        await self._db.delete(rule)
        await self._db.commit()
        return True

    async def list_log(
        self,
        lead_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[LeadTransitionLog]:
        stmt = select(LeadTransitionLog)
        if lead_id is not None:
            stmt = stmt.where(LeadTransitionLog.lead_id == lead_id)
        stmt = (
            stmt.order_by(LeadTransitionLog.created_at.desc(), LeadTransitionLog.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._db.execute(stmt)
        return list(result.scalars().all())
