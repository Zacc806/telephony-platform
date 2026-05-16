import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
from app.clients.bitrix import BitrixClient


@pytest.fixture
def client():
    return BitrixClient(webhook_url="https://test.bitrix24.ru/rest/1/token/")


@pytest.mark.asyncio
async def test_call_api_success(client):
    """call_api sends POST and returns parsed JSON result."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {"result": {"ID": "42"}}

    with patch.object(client._http, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response
        result = await client.call_api("crm.lead.get", {"ID": 42})

    assert result == {"ID": "42"}
    mock_post.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_api_raises_on_http_error(client):
    """call_api raises httpx.HTTPStatusError on 4xx/5xx."""
    with patch.object(client._http, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = MagicMock(
            raise_for_status=MagicMock(side_effect=httpx.HTTPStatusError(
                "404", request=MagicMock(), response=MagicMock()
            ))
        )
        with pytest.raises(httpx.HTTPStatusError):
            await client.call_api("crm.lead.get", {"ID": 99})


@pytest.mark.asyncio
async def test_register_call(client):
    """register_call calls telephony.externalcall.register."""
    with patch.object(client, "call_api", new_callable=AsyncMock) as mock_api:
        mock_api.return_value = {"CALL_ID": "call_abc"}
        result = await client.register_call(
            user_id="1",
            phone="77011234567",
            crm_entity_id="100",
        )
    assert result == "call_abc"
    mock_api.assert_awaited_once()
    assert mock_api.call_args[0][0] == "telephony.externalcall.register"


@pytest.mark.asyncio
async def test_finish_call(client):
    """finish_call calls telephony.externalcall.finish."""
    with patch.object(client, "call_api", new_callable=AsyncMock) as mock_api:
        mock_api.return_value = {"ID": "100"}
        await client.finish_call(
            call_id="call_abc",
            user_id="1",
            duration=120,
            status_code="200",
        )
    mock_api.assert_awaited_once()
    assert mock_api.call_args[0][0] == "telephony.externalcall.finish"


@pytest.mark.asyncio
async def test_update_lead_status(client):
    """update_lead updates CRM lead fields."""
    with patch.object(client, "call_api", new_callable=AsyncMock) as mock_api:
        mock_api.return_value = True
        await client.update_lead(bitrix_id="100", fields={"STATUS_ID": "IN_PROCESS"})
    mock_api.assert_awaited_once()
    assert mock_api.call_args[0][0] == "crm.lead.update"
