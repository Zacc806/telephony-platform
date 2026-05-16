import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch


@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_inbound_call_known_number_creates_lead():
    """Inbound call on tracked number creates lead with channel tag."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 42,
            "channel": "instagram",
            "action": "queued",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77011234567",
                "called_number": "77273334455",
                "asterisk_unique_id": "inb-001",
            })
    assert resp.status_code == 200
    assert resp.json()["channel"] == "instagram"
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_inbound_call_unknown_number_creates_lead_no_channel():
    """Inbound call on untracked number creates lead without channel."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 43,
            "channel": None,
            "action": "queued",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77099999999",
                "called_number": "77000000000",
                "asterisk_unique_id": "inb-002",
            })
    assert resp.status_code == 200
    assert resp.json()["channel"] is None


@pytest.mark.asyncio
async def test_inbound_call_duplicate_returns_existing_lead():
    """Repeat inbound from same number returns existing lead."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 10,
            "channel": "facebook",
            "action": "existing_lead",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77011111111",
                "called_number": "77273334456",
                "asterisk_unique_id": "inb-003",
            })
    assert resp.status_code == 200
    assert resp.json()["lead_id"] == 10
