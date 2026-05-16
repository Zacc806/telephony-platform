import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch


@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_call_result_webhook_answered():
    from app.main import app
    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 1, "lead_status": "answered",
            "next_action": "none", "delay_seconds": 0,
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "abc-123",
                "result": "answered",
                "duration_seconds": 95,
            })
    assert resp.status_code == 200
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_result_webhook_no_answer():
    from app.main import app
    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 1, "lead_status": "in_progress",
            "next_action": "call", "delay_seconds": 1200,
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "abc-456",
                "result": "no_answer",
                "duration_seconds": 0,
            })
    assert resp.status_code == 200
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_result_webhook_unknown_call_returns_404():
    from app.main import app
    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.side_effect = ValueError("Call not found")
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "unknown-999",
                "result": "no_answer",
                "duration_seconds": 0,
            })
    assert resp.status_code == 404
