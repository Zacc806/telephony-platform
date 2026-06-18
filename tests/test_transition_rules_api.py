import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from httpx import AsyncClient, ASGITransport

from app.services.transition_rule_service import TransitionRuleService
from app.schemas.transition_rule import TransitionRuleCreate, TransitionRuleUpdate
from app.models.transition_rule import TransitionRule, TriggerType, DelayStrategy
from app.models.transition_log import LeadTransitionLog
from app.models.lead import LeadStatus
from app.models.call import CallResult


@pytest.fixture
def mock_db():
    db = MagicMock(spec=AsyncSession)
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.delete = AsyncMock()
    return db


def make_rule(name="answered") -> TransitionRule:
    rule = TransitionRule(
        name=name,
        trigger_type=TriggerType.CALL_RESULT,
        call_result=CallResult.ANSWERED,
        to_status=LeadStatus.ANSWERED,
        actions=[],
        delay_strategy=DelayStrategy.NONE,
        fixed_delay_seconds=0,
        increments_attempt=True,
        priority=10,
        is_active=True,
    )
    rule.id = 1
    rule.created_at = datetime.now(timezone.utc)
    rule.updated_at = datetime.now(timezone.utc)
    return rule


# ── schema validation ───────────────────────────────────────────────────────

def test_schema_rejects_unknown_action():
    with pytest.raises(ValueError, match="unknown action type"):
        TransitionRuleCreate(
            name="bad", trigger_type=TriggerType.CALL_RESULT,
            actions=[{"type": "nope"}],
        )


def test_schema_rejects_inverted_attempt_range():
    with pytest.raises(ValueError, match="attempt_min must be <= attempt_max"):
        TransitionRuleCreate(
            name="bad", trigger_type=TriggerType.CALL_RESULT,
            attempt_min=8, attempt_max=2,
        )


# ── service CRUD ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_rule(mock_db):
    result = MagicMock()
    result.scalar_one_or_none.return_value = None  # no duplicate
    mock_db.execute.return_value = result

    svc = TransitionRuleService(mock_db)
    await svc.create(TransitionRuleCreate(
        name="answered", trigger_type=TriggerType.CALL_RESULT,
        call_result=CallResult.ANSWERED, to_status=LeadStatus.ANSWERED,
    ))
    mock_db.add.assert_called_once()
    added = mock_db.add.call_args[0][0]
    assert added.name == "answered"


@pytest.mark.asyncio
async def test_create_duplicate_raises(mock_db):
    result = MagicMock()
    result.scalar_one_or_none.return_value = make_rule()
    mock_db.execute.return_value = result

    svc = TransitionRuleService(mock_db)
    with pytest.raises(ValueError, match="already exists"):
        await svc.create(TransitionRuleCreate(
            name="answered", trigger_type=TriggerType.CALL_RESULT,
        ))


@pytest.mark.asyncio
async def test_update_rule(mock_db):
    rule = make_rule()
    result = MagicMock()
    result.scalar_one_or_none.return_value = rule
    mock_db.execute.return_value = result

    svc = TransitionRuleService(mock_db)
    updated = await svc.update(1, TransitionRuleUpdate(is_active=False, priority=99))
    assert updated.is_active is False
    assert updated.priority == 99
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_rule(mock_db):
    rule = make_rule()
    result = MagicMock()
    result.scalar_one_or_none.return_value = rule
    mock_db.execute.return_value = result

    svc = TransitionRuleService(mock_db)
    assert await svc.delete(1) is True
    mock_db.delete.assert_awaited_once_with(rule)


@pytest.mark.asyncio
async def test_list_log(mock_db):
    log = LeadTransitionLog(lead_id=1, trigger_type=TriggerType.CALL_RESULT)
    result = MagicMock()
    result.scalars.return_value.all.return_value = [log]
    mock_db.execute.return_value = result

    svc = TransitionRuleService(mock_db)
    rows = await svc.list_log(lead_id=1)
    assert rows == [log]


# ── API endpoints ────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_api_create_rule():
    from app.main import app
    with patch("app.routers.transition_rules.TransitionRuleService") as MockSvc:
        MockSvc.return_value.create = AsyncMock(return_value=make_rule())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/transition-rules/", json={
                "name": "answered",
                "trigger_type": "call_result",
                "call_result": "answered",
                "to_status": "answered",
            })
    assert resp.status_code == 201
    assert resp.json()["name"] == "answered"


@pytest.mark.asyncio
async def test_api_create_duplicate_returns_409():
    from app.main import app
    with patch("app.routers.transition_rules.TransitionRuleService") as MockSvc:
        MockSvc.return_value.create = AsyncMock(side_effect=ValueError("already exists"))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/transition-rules/", json={
                "name": "answered", "trigger_type": "call_result",
            })
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_api_get_missing_returns_404():
    from app.main import app
    with patch("app.routers.transition_rules.TransitionRuleService") as MockSvc:
        MockSvc.return_value.get = AsyncMock(return_value=None)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/transition-rules/999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_api_audit_log():
    from app.main import app
    with patch("app.routers.transition_rules.TransitionRuleService") as MockSvc:
        MockSvc.return_value.list_log = AsyncMock(return_value=[])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/transition-rules/audit-log?lead_id=1")
    assert resp.status_code == 200
    assert resp.json() == []
