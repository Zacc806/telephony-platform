from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.tracking_number import TrackingNumber
from app.schemas.tracking_number import TrackingNumberCreate, TrackingNumberUpdate
import logging

logger = logging.getLogger(__name__)


class TrackingService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def create(self, data: TrackingNumberCreate) -> TrackingNumber:
        """Create a new tracking number. Raises ValueError if phone already exists."""
        existing = await self._get_by_phone(data.phone_number)
        if existing:
            raise ValueError(
                f"TrackingNumber {data.phone_number} already exists (id={existing.id})"
            )
        tn = TrackingNumber(
            phone_number=data.phone_number,
            channel=data.channel,
            description=data.description,
            is_active=data.is_active,
        )
        self._db.add(tn)
        await self._db.commit()
        await self._db.refresh(tn)
        logger.info(f"TrackingNumber created: {tn.phone_number} -> {tn.channel}")
        return tn

    async def get(self, tracking_id: int) -> TrackingNumber | None:
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.id == tracking_id)
        )
        return result.scalar_one_or_none()

    async def list_active(self) -> list[TrackingNumber]:
        """Return all active tracking numbers."""
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.is_active == True)  # noqa: E712
        )
        return result.scalars().all()

    async def list_all(self) -> list[TrackingNumber]:
        """Return all tracking numbers (active and inactive)."""
        result = await self._db.execute(select(TrackingNumber))
        return result.scalars().all()

    async def update(
        self, tracking_id: int, data: TrackingNumberUpdate
    ) -> TrackingNumber | None:
        tn = await self.get(tracking_id)
        if not tn:
            return None
        if data.channel is not None:
            tn.channel = data.channel
        if data.description is not None:
            tn.description = data.description
        if data.is_active is not None:
            tn.is_active = data.is_active
        await self._db.commit()
        await self._db.refresh(tn)
        return tn

    async def delete(self, tracking_id: int) -> bool:
        tn = await self.get(tracking_id)
        if not tn:
            return False
        await self._db.delete(tn)
        await self._db.commit()
        return True

    async def lookup_channel(self, phone_number: str) -> str | None:
        """
        Look up the marketing channel for an inbound call number.
        Returns None if number is not tracked or inactive.
        """
        tn = await self._get_by_phone(phone_number)
        if tn and tn.is_active:
            return tn.channel
        return None

    async def _get_by_phone(self, phone_number: str) -> TrackingNumber | None:
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.phone_number == phone_number)
        )
        return result.scalar_one_or_none()
