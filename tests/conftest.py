import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture
def mock_ami():
    """Mock AMI client — no real Asterisk needed for tests."""
    ami = MagicMock()
    ami.originate = AsyncMock(return_value={"Response": "Success"})
    ami.hangup = AsyncMock(return_value={"Response": "Success"})
    ami.send_action = AsyncMock(return_value={"Response": "Success"})
    return ami
