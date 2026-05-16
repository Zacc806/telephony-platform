import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
from app.clients.whatsapp import WhatsAppClient


@pytest.fixture
def client():
    return WhatsAppClient(
        token="test_token",
        phone_id="123456789",
        from_number="+77010000000",
    )


@pytest.mark.asyncio
async def test_send_message_success(client):
    """send_message sends POST to Meta API and returns message_id."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "messages": [{"id": "wamid.abc123"}]
    }

    with patch.object(client._http, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response
        message_id = await client.send_message(
            to_phone="+77011234567",
            text="Здравствуйте! Когда вам удобно?"
        )

    assert message_id == "wamid.abc123"
    mock_post.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_message_raises_on_http_error(client):
    """send_message raises on HTTP error."""
    with patch.object(client._http, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = MagicMock(
            raise_for_status=MagicMock(
                side_effect=httpx.HTTPStatusError(
                    "401", request=MagicMock(), response=MagicMock()
                )
            )
        )
        with pytest.raises(httpx.HTTPStatusError):
            await client.send_message("+77011234567", "test")


@pytest.mark.asyncio
async def test_send_message_returns_none_when_not_configured():
    """send_message returns None gracefully when token is not set."""
    client = WhatsAppClient(token="", phone_id="", from_number="")
    result = await client.send_message("+77011234567", "test")
    assert result is None
