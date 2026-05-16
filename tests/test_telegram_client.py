import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.clients.telegram import TelegramClient


@pytest.fixture
def client():
    return TelegramClient(bot_token="123456:TEST", chat_id="-100999")


@pytest.mark.asyncio
async def test_send_alert_success(client):
    """send_alert sends POST to Telegram API."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {"ok": True, "result": {"message_id": 42}}

    with patch.object(client._http, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response
        await client.send_alert("🚨 SIP упал!")

    mock_post.assert_awaited_once()
    call_kwargs = mock_post.call_args[1]
    assert "🚨 SIP упал!" in str(call_kwargs)


@pytest.mark.asyncio
async def test_send_alert_returns_none_when_not_configured():
    """send_alert returns None gracefully when bot_token is not set."""
    client = TelegramClient(bot_token="", chat_id="")
    result = await client.send_alert("test alert")
    assert result is None
