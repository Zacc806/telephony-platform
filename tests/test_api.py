import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timezone


# Patch AMI connection for all tests in this file
@pytest.fixture(autouse=True)
def mock_ami_connect():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock):
        with patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
            yield


@pytest.fixture
def mock_lead():
    lead = MagicMock()
    lead.id = 1
    lead.phone = "77011234567"
    lead.name = "Иван"
    lead.source = "instagram"
    lead.source_number = None
    lead.status = "new"
    lead.attempt_count = 0
    lead.assigned_manager_id = None
    lead.bitrix_id = None
    lead.scheduled_at = None
    lead.is_duplicate = False
    lead.created_at = datetime.now(timezone.utc)
    lead.updated_at = datetime.now(timezone.utc)
    lead.model_config = {"from_attributes": True}
    return lead


@pytest.mark.asyncio
async def test_health_endpoint():
    from app.main import app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_create_lead_returns_201(mock_lead):
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockService, \
         patch("app.routers.leads.dial_lead") as mock_dial, \
         patch("app.routers.leads.push_lead_to_bitrix") as mock_push:
        instance = MockService.return_value
        instance.create_lead = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/leads/", json={
                "phone": "77011234567",
                "name": "Иван",
                "source": "instagram"
            })

    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_get_lead_not_found():
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockService:
        instance = MockService.return_value
        instance.get_lead = AsyncMock(return_value=None)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/leads/999")

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_lead_schedules_call_when_not_duplicate(mock_lead):
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockService, \
         patch("app.routers.leads.dial_lead") as mock_dial, \
         patch("app.routers.leads.push_lead_to_bitrix") as mock_push:
        instance = MockService.return_value
        mock_lead.is_duplicate = False
        instance.create_lead = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/leads/", json={
                "phone": "77011234567",
                "name": "Иван",
                "source": "instagram",
            })

    assert resp.status_code == 201
    mock_dial.apply_async.assert_called_once()
    mock_push.apply_async.assert_called_once()
