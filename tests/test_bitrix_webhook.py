import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch


@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_bitrix_call_button_triggers_dial():
    """Manager pressing Call button in Bitrix triggers dial_lead task."""
    from app.main import app
    with patch("app.routers.webhooks.handle_bitrix_event_async", new_callable=AsyncMock) as mock_h:
        mock_h.return_value = {"status": "ok", "action": "dial_queued"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/bitrix", json={
                "event": "ONCRMLEADCALLADD",
                "data": {
                    "FIELDS": {
                        "LEAD_ID": "42",
                        "PHONE": "77011234567",
                        "MANAGER_ID": "101",
                    }
                },
                "auth": {"domain": "test.bitrix24.ru"},
            })
    assert resp.status_code == 200
    assert resp.json()["action"] == "dial_queued"
    mock_h.assert_awaited_once()


@pytest.mark.asyncio
async def test_bitrix_lead_created_event():
    """New lead in Bitrix triggers local lead creation."""
    from app.main import app
    with patch("app.routers.webhooks.handle_bitrix_event_async", new_callable=AsyncMock) as mock_h:
        mock_h.return_value = {"status": "ok", "action": "lead_synced"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/bitrix", json={
                "event": "ONCRMLEADADD",
                "data": {
                    "FIELDS": {
                        "ID": "99",
                        "NAME": "Клиент",
                        "PHONE": [{"VALUE": "77022222222"}],
                        "SOURCE_ID": "WEB",
                    }
                },
                "auth": {"domain": "test.bitrix24.ru"},
            })
    assert resp.status_code == 200
    mock_h.assert_awaited_once()


@pytest.mark.asyncio
async def test_bitrix_unknown_event_returns_ok():
    """Unknown Bitrix event returns 200 OK (graceful ignore)."""
    from app.main import app
    with patch("app.routers.webhooks.handle_bitrix_event_async", new_callable=AsyncMock) as mock_h:
        mock_h.return_value = {"status": "ok", "action": "ignored"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/bitrix", json={
                "event": "ONCRMDEALUPDATE",
                "data": {},
                "auth": {},
            })
    assert resp.status_code == 200
