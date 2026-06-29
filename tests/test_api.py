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
    lead.funnel_stage = "R0"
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
async def test_update_status_to_scheduled_triggers_dial():
    """Setting status=SCHEDULED with scheduled_at triggers dial_lead task."""
    from app.main import app
    from datetime import datetime, timezone, timedelta

    future_time = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()

    with patch("app.routers.leads.LeadService") as MockService, \
         patch("app.routers.leads.dial_lead") as mock_dial:

        mock_lead = MagicMock()
        mock_lead.id = 1
        mock_lead.phone = "77011234567"
        mock_lead.name = "Иван"
        mock_lead.source = "instagram"
        mock_lead.source_number = None
        mock_lead.status = "scheduled"
        mock_lead.funnel_stage = "R0"
        mock_lead.attempt_count = 1
        mock_lead.assigned_manager_id = "101"
        mock_lead.bitrix_id = None
        mock_lead.scheduled_at = future_time
        mock_lead.is_duplicate = False
        mock_lead.created_at = datetime.now(timezone.utc)
        mock_lead.updated_at = datetime.now(timezone.utc)

        instance = MockService.return_value
        instance.update_status = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.patch("/leads/1/status", json={
                "status": "scheduled",
                "scheduled_at": future_time,
            })

    assert resp.status_code == 200
    mock_dial.apply_async.assert_called_once()
    # Verify countdown > 0 (scheduled in future)
    call_kwargs = mock_dial.apply_async.call_args[1]
    assert call_kwargs["countdown"] > 0


@pytest.mark.asyncio
async def test_create_lead_schedules_call_when_not_duplicate(mock_lead):
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockService, \
         patch("app.routers.leads.dial_lead") as mock_dial, \
         patch("app.routers.leads.push_lead_to_bitrix") as mock_push:
        instance = MockService.return_value
        mock_lead.is_duplicate = False
        # v1.1: auto-dial only fires when the lead has a manager assigned.
        mock_lead.assigned_manager_id = "101"
        instance.create_lead = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/leads/", json={
                "phone": "77011234567",
                "name": "Иван",
                "source": "instagram",
            })

    assert resp.status_code == 201
    mock_dial.apply_async.assert_called_once()
    assert mock_dial.apply_async.call_args[1]["kwargs"]["manager_extension"] == "101"
    mock_push.apply_async.assert_called_once()


# --- Monitoring endpoints + dashboard -------------------------------------


def _stats_payload():
    return {
        "generated_at": datetime.now(timezone.utc),
        "leads_by_status": {"new": 3, "in_progress": 1, "answered": 2},
        "leads_by_funnel": {"R0": 4, "R1": 2},
        "attempt_distribution": {"0": 3, "1": 2, "2": 1},
        "calls_last_hour": {"answered": 2, "no_answer": 1, "pending": 0},
        "calls_last_24h": {"answered": 5, "no_answer": 3, "pending": 1},
        "totals": {"leads": 6, "calls": 9, "calls_last_24h": 9},
    }


def _mock_call():
    c = MagicMock()
    c.id = 10
    c.lead_id = 1
    c.manager_id = "101"
    c.direction = "outbound"
    c.result = "answered"
    c.duration_seconds = 42
    c.recording_path = "/rec/10.wav"
    c.asterisk_unique_id = "tok"
    c.started_at = datetime.now(timezone.utc)
    c.ended_at = datetime.now(timezone.utc)
    return c


@pytest.mark.asyncio
async def test_stats_endpoint_returns_snapshot():
    from app.main import app
    with patch("app.routers.calls.CallService") as MockService:
        MockService.return_value.stats = AsyncMock(return_value=_stats_payload())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/calls/stats")
    assert resp.status_code == 200
    body = resp.json()
    assert body["totals"]["leads"] == 6
    assert body["leads_by_status"]["new"] == 3
    assert body["calls_last_hour"]["answered"] == 2


@pytest.mark.asyncio
async def test_list_calls_passes_filters():
    from app.main import app
    with patch("app.routers.calls.CallService") as MockService:
        instance = MockService.return_value
        instance.list_calls = AsyncMock(return_value=[_mock_call()])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/calls?lead_id=1&result=answered&limit=10")
    assert resp.status_code == 200
    assert resp.json()[0]["id"] == 10
    kwargs = instance.list_calls.call_args[1]
    assert kwargs["lead_id"] == 1
    assert kwargs["limit"] == 10


@pytest.mark.asyncio
async def test_lead_calls_history_404_when_lead_missing():
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockLead, \
         patch("app.routers.leads.CallService") as MockCall:
        MockLead.return_value.get_lead = AsyncMock(return_value=None)
        MockCall.return_value.list_calls = AsyncMock(return_value=[])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/leads/999/calls")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_lead_calls_history_returns_calls(mock_lead):
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockLead, \
         patch("app.routers.leads.CallService") as MockCall:
        MockLead.return_value.get_lead = AsyncMock(return_value=mock_lead)
        MockCall.return_value.list_calls = AsyncMock(return_value=[_mock_call()])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/leads/1/calls")
    assert resp.status_code == 200
    assert resp.json()[0]["lead_id"] == 1


@pytest.mark.asyncio
async def test_dashboard_page_served():
    from app.main import app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/dashboard")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Telephony Monitoring" in resp.text
