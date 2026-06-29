import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.transition_rule import TransitionRule
from app.services.transition_engine import TransitionEngine


@pytest.fixture(autouse=True)
def _disable_auth():
    """
    Neutralize API-key and webhook-secret auth for the test app so endpoint
    tests don't have to thread credentials through every request. Auth logic
    itself is independent of these handlers and not exercised here.
    """
    from app.main import app
    from app.security import require_api_key
    from app.routers.webhooks import verify_webhook_secret

    app.dependency_overrides[require_api_key] = lambda: None
    app.dependency_overrides[verify_webhook_secret] = lambda: None
    # The Bitrix token check is a plain function (not a dependency), so patch it.
    with patch("app.routers.webhooks.verify_bitrix_token", return_value=True):
        yield
    app.dependency_overrides.pop(require_api_key, None)
    app.dependency_overrides.pop(verify_webhook_secret, None)


@pytest.fixture
def mock_ami():
    """Mock AMI client — no real Asterisk needed for tests."""
    ami = MagicMock()
    ami.originate = AsyncMock(return_value={"Response": "Success"})
    ami.hangup = AsyncMock(return_value={"Response": "Success"})
    ami.send_action = AsyncMock(return_value={"Response": "Success"})
    return ami


def build_default_rules() -> list[TransitionRule]:
    """
    Materialize the default seed ruleset as TransitionRule ORM objects (no DB),
    ordered like the engine's query (priority, id). Used to exercise the engine
    against the default behavior without a database.
    """
    from app.services.default_transition_rules import default_rules

    rules: list[TransitionRule] = []
    for i, create in enumerate(default_rules(), start=1):
        rule = TransitionRule(**create.model_dump())
        rule.id = i
        rules.append(rule)
    rules.sort(key=lambda r: (r.priority, r.id))
    return rules


def patch_default_rules():
    """
    Context manager / fixture helper: patch TransitionEngine._load_rules to serve
    the default ruleset filtered by trigger_type (mirrors the real query).
    """
    rules = build_default_rules()

    async def _load(self, trigger_type):
        return [r for r in rules if r.trigger_type == trigger_type]

    return patch.object(TransitionEngine, "_load_rules", _load)


@pytest.fixture
def default_rules_engine():
    """Patch the engine to use the default seed ruleset (no DB)."""
    with patch_default_rules():
        yield
