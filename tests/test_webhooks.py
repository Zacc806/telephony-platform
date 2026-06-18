import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone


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
async def test_process_call_result_persists_log_and_dispatches():
    """End-to-end (no DB): engine drives status, audit log is added, dial enqueued."""
    from app.routers import webhooks
    from app.routers.webhooks import process_call_result_async, CallResultPayload
    from app.models.lead import Lead, LeadStatus
    from app.models.funnel import FunnelStage
    from app.models.call import Call, CallResult, CallDirection
    from tests.conftest import patch_default_rules

    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.asterisk_unique_id = "abc-789"
    call.manager_id = "101"
    call.bitrix_call_id = None

    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.attempt_count = 1
    lead.status = LeadStatus.IN_PROGRESS
    lead.funnel_stage = FunnelStage.R0  # first dial no-answer -> enters R7
    lead.bitrix_id = None

    db = MagicMock()
    call_result = MagicMock()
    call_result.scalar_one_or_none.return_value = call
    lead_result = MagicMock()
    lead_result.scalar_one_or_none.return_value = lead
    db.execute = AsyncMock(side_effect=[call_result, lead_result])
    db.add = MagicMock()
    db.commit = AsyncMock()

    payload = CallResultPayload(
        asterisk_unique_id="abc-789", result="no_answer", duration_seconds=0
    )

    with patch_default_rules(), \
         patch.object(webhooks.dial_lead, "apply_async") as mock_dial:
        out = await process_call_result_async(payload, db)

    # audit log row was added before commit
    assert db.add.call_count == 1
    added = db.add.call_args[0][0]
    assert added.lead_id == 1
    assert added.trigger_type.value == "call_result"
    # next call enqueued
    mock_dial.assert_called_once()
    assert out["next_action"] == "call"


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
