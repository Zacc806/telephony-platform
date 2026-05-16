import pytest
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.tracking_service import TrackingService
from app.schemas.tracking_number import TrackingNumberCreate, TrackingNumberUpdate
from app.models.tracking_number import TrackingNumber


@pytest.fixture
def mock_db():
    db = MagicMock(spec=AsyncSession)
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.delete = AsyncMock()
    return db


def make_tracking_number(phone: str = "77273334455", channel: str = "instagram") -> TrackingNumber:
    tn = TrackingNumber()
    tn.id = 1
    tn.phone_number = phone
    tn.channel = channel
    tn.description = "Реклама Instagram"
    tn.is_active = True
    return tn


@pytest.mark.asyncio
async def test_create_tracking_number(mock_db):
    """TrackingNumber is created with given phone and channel."""
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None  # no duplicate
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    data = TrackingNumberCreate(phone_number="77273334455", channel="instagram")
    await svc.create(data)

    mock_db.add.assert_called_once()
    added = mock_db.add.call_args[0][0]
    assert added.phone_number == "77273334455"
    assert added.channel == "instagram"
    assert added.is_active is True


@pytest.mark.asyncio
async def test_create_duplicate_raises(mock_db):
    """Duplicate phone number raises ValueError."""
    existing = make_tracking_number()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = existing
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    data = TrackingNumberCreate(phone_number="77273334455", channel="instagram")
    with pytest.raises(ValueError, match="already exists"):
        await svc.create(data)


@pytest.mark.asyncio
async def test_lookup_by_phone_found(mock_db):
    """lookup_channel returns channel for a known active number."""
    existing = make_tracking_number(phone="77273334455", channel="facebook")
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = existing
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.lookup_channel("77273334455")

    assert result == "facebook"


@pytest.mark.asyncio
async def test_lookup_by_phone_not_found(mock_db):
    """lookup_channel returns None for unknown number."""
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.lookup_channel("77000000000")

    assert result is None


@pytest.mark.asyncio
async def test_update_tracking_number(mock_db):
    """update changes channel and is_active."""
    existing = make_tracking_number()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = existing
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    updated = await svc.update(1, TrackingNumberUpdate(channel="google", is_active=False))

    assert updated.channel == "google"
    assert updated.is_active is False
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_returns_active_only(mock_db):
    """list_active returns only active tracking numbers."""
    tn1 = make_tracking_number("77271111111", "instagram")
    tn2 = make_tracking_number("77272222222", "facebook")

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [tn1, tn2]
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.list_active()

    assert len(result) == 2


# ── API tests ────────────────────────────────────────────────────────────────
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch
from datetime import datetime, timezone


@pytest.fixture
def mock_ami_for_tracking():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_api_create_tracking_number(mock_ami_for_tracking):
    from app.main import app
    with patch("app.routers.tracking.TrackingService") as MockSvc:
        tn = make_tracking_number("77273334455", "instagram")
        tn.id = 1
        tn.created_at = datetime.now(timezone.utc)
        MockSvc.return_value.create = AsyncMock(return_value=tn)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/tracking-numbers/", json={
                "phone_number": "77273334455",
                "channel": "instagram",
            })
    assert resp.status_code == 201
    assert resp.json()["channel"] == "instagram"


@pytest.mark.asyncio
async def test_api_create_duplicate_returns_409(mock_ami_for_tracking):
    from app.main import app
    with patch("app.routers.tracking.TrackingService") as MockSvc:
        MockSvc.return_value.create = AsyncMock(
            side_effect=ValueError("already exists")
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/tracking-numbers/", json={
                "phone_number": "77273334455",
                "channel": "instagram",
            })
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_api_list_tracking_numbers(mock_ami_for_tracking):
    from app.main import app
    with patch("app.routers.tracking.TrackingService") as MockSvc:
        MockSvc.return_value.list_active = AsyncMock(return_value=[])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/tracking-numbers/")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
