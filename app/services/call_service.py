"""Read-only queries over calls and an aggregated operational snapshot.

Powers the monitoring endpoints (call history + `/stats`) and the dashboard.
Like the other services it takes an ``AsyncSession`` and only reads — nothing
here mutates ORM state, so there is nothing for the caller to commit.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.call import Call, CallDirection, CallResult
from app.models.funnel import FunnelStage
from app.models.lead import Lead, LeadStatus


class CallService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def list_calls(
        self,
        lead_id: int | None = None,
        result: CallResult | None = None,
        direction: CallDirection | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Call]:
        """List calls newest-first, optionally filtered."""
        stmt = select(Call)
        if lead_id is not None:
            stmt = stmt.where(Call.lead_id == lead_id)
        if result is not None:
            stmt = stmt.where(Call.result == result)
        if direction is not None:
            stmt = stmt.where(Call.direction == direction)
        if since is not None:
            stmt = stmt.where(Call.started_at >= since)
        stmt = (
            stmt.order_by(Call.started_at.desc(), Call.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result_set = await self._db.execute(stmt)
        return list(result_set.scalars().all())

    async def stats(self, now: datetime | None = None) -> dict:
        """Aggregated operational snapshot for the dashboard.

        ``now`` is injectable so the time-window buckets stay testable.
        """
        now = now or datetime.now(timezone.utc)
        last_hour = now - timedelta(hours=1)
        last_24h = now - timedelta(hours=24)

        return {
            "generated_at": now,
            "leads_by_status": await self._count_by(Lead.status, LeadStatus),
            "leads_by_funnel": await self._count_by(Lead.funnel_stage, FunnelStage),
            "attempt_distribution": await self._attempt_distribution(),
            "calls_last_hour": await self._calls_by_result(since=last_hour),
            "calls_last_24h": await self._calls_by_result(since=last_24h),
            "totals": {
                "leads": await self._scalar(select(func.count()).select_from(Lead)),
                "calls": await self._scalar(select(func.count()).select_from(Call)),
                "calls_last_24h": await self._scalar(
                    select(func.count()).select_from(Call).where(Call.started_at >= last_24h)
                ),
            },
        }

    async def _count_by(self, column, enum_cls) -> dict[str, int]:
        """``{enum_value: count}`` for every member of ``enum_cls`` (zero-filled)."""
        stmt = select(column, func.count()).group_by(column)
        rows = (await self._db.execute(stmt)).all()
        counts = {member.value: 0 for member in enum_cls}
        for value, count in rows:
            # value is the enum member (SQLAlchemy decodes it back); fall back to str.
            key = value.value if hasattr(value, "value") else str(value)
            counts[key] = count
        return counts

    async def _calls_by_result(self, since: datetime) -> dict[str, int]:
        """Call counts by result in the window; NULL result is bucketed 'pending'."""
        stmt = (
            select(Call.result, func.count())
            .where(Call.started_at >= since)
            .group_by(Call.result)
        )
        rows = (await self._db.execute(stmt)).all()
        counts = {member.value: 0 for member in CallResult}
        counts["pending"] = 0
        for value, count in rows:
            if value is None:
                counts["pending"] = count
            else:
                counts[value.value] = count
        return counts

    async def _attempt_distribution(self) -> dict[str, int]:
        """``{attempt_count: number_of_leads}``, keyed by string for JSON."""
        stmt = (
            select(Lead.attempt_count, func.count())
            .group_by(Lead.attempt_count)
            .order_by(Lead.attempt_count)
        )
        rows = (await self._db.execute(stmt)).all()
        return {str(attempts): count for attempts, count in rows}

    async def _scalar(self, stmt) -> int:
        return (await self._db.execute(stmt)).scalar_one()
