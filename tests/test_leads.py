import pytest
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.lead_service import LeadService
from app.schemas.lead import LeadCreate
from app.models.lead import Lead, LeadStatus
import app.models.call  # noqa: F401 — ensures SQLAlchemy can resolve the Call relationship on Lead


@pytest.fixture
def mock_db():
    db = MagicMock(spec=AsyncSession)
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_create_lead_new(mock_db):
    """New lead is created with status NEW when no duplicate exists."""
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = None
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    lead_data = LeadCreate(phone="77011234567", name="Иван", source="instagram")
    await service.create_lead(lead_data)

    mock_db.add.assert_called_once()
    mock_db.commit.assert_awaited_once()
    added_lead = mock_db.add.call_args[0][0]
    assert added_lead.phone == "77011234567"
    assert added_lead.status == LeadStatus.NEW
    assert added_lead.is_duplicate is False


@pytest.mark.asyncio
async def test_create_lead_duplicate_in_progress_returns_existing(mock_db):
    """Duplicate lead 'in_progress' returns existing lead without creating new one."""
    existing = Lead()
    existing.id = 1
    existing.phone = "77011234567"
    existing.status = LeadStatus.IN_PROGRESS
    existing.is_duplicate = False

    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = existing
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    result = await service.create_lead(LeadCreate(phone="77011234567"))

    assert result.id == 1
    assert result.is_duplicate is True
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_create_lead_rejected_reactivates_existing(mock_db):
    """Duplicate with REJECTED status reactivates the lead (resets to NEW)."""
    existing = Lead()
    existing.id = 1
    existing.phone = "77011234567"
    existing.status = LeadStatus.REJECTED
    existing.attempt_count = 3
    existing.reject_reason = "Не интересно"

    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = existing
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    result = await service.create_lead(LeadCreate(phone="77011234567"))

    # Should NOT create a new Lead (an audit-log row may be added, but no Lead)
    for call in mock_db.add.call_args_list:
        assert not isinstance(call[0][0], Lead)
    # Should reset status to NEW
    assert existing.status == LeadStatus.NEW
    assert existing.attempt_count == 0
    assert existing.reject_reason is None


@pytest.mark.asyncio
async def test_increment_attempt(mock_db):
    """attempt_count increases by 1 on each call attempt."""
    lead = Lead()
    lead.id = 1
    lead.attempt_count = 2

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = lead
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    await service.increment_attempt(lead_id=1)

    assert lead.attempt_count == 3
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_status(mock_db):
    """Lead status is updated correctly."""
    lead = Lead()
    lead.id = 1
    lead.status = LeadStatus.NEW

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = lead
    mock_db.execute.return_value = mock_result

    from app.schemas.lead import LeadStatusUpdate
    service = LeadService(mock_db)
    await service.update_status(1, LeadStatusUpdate(
        status=LeadStatus.REJECTED,
        reject_reason="Не интересно"
    ))

    assert lead.status == LeadStatus.REJECTED
    assert lead.reject_reason == "Не интересно"
    mock_db.commit.assert_awaited_once()
