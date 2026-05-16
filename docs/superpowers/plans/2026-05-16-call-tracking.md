# Telephony Platform — Подпроект 3: Колл-трекинг

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Реализовать систему колл-трекинга — 30 виртуальных номеров Freedom маппятся на каналы привлечения (Instagram, Facebook, сайт ЖК и т.д.), входящие звонки автоматически создают лид с правильным тегом источника.

**Architecture:** Новая модель `TrackingNumber` хранит маппинг номер→канал в PostgreSQL. Когда Asterisk принимает входящий звонок, он шлёт вебхук на `POST /webhooks/inbound-call` — платформа смотрит номер в таблице, создаёт лид с тегом канала и ставит звонок в очередь менеджеров. CRUD-API позволяет управлять трекинговыми номерами. Alembic-миграция добавляет таблицу.

**Tech Stack:** Существующий стек (FastAPI, SQLAlchemy async, Alembic, PostgreSQL). Новых зависимостей не требуется.

---

## Файловая структура

```
app/
├── models/
│   └── tracking_number.py       # TrackingNumber модель
├── schemas/
│   └── tracking_number.py       # Pydantic схемы
├── services/
│   └── tracking_service.py      # Бизнес-логика: lookup по номеру, CRUD
├── routers/
│   ├── tracking.py              # CRUD /tracking-numbers/
│   └── webhooks.py              # MODIFY: добавить POST /webhooks/inbound-call
├── migrations/versions/
│   └── XXXX_add_tracking_numbers.py  # Alembic миграция
tests/
├── test_tracking.py             # Тесты TrackingService + API
└── test_inbound_webhook.py      # Тесты входящего звонка
```

**Изменяемые файлы:**
- `app/models/__init__.py` — добавить импорт TrackingNumber
- `app/migrations/env.py` — уже настроен (автоматически подхватит новую модель)
- `app/routers/webhooks.py` — добавить `/webhooks/inbound-call`
- `app/main.py` — подключить `tracking` роутер

---

## Task 1: TrackingNumber модель + миграция

**Files:**
- Create: `app/models/tracking_number.py`
- Modify: `app/models/__init__.py`

- [ ] **Шаг 1.1: Создать `app/models/tracking_number.py`**

```python
from datetime import datetime, timezone
from sqlalchemy import String, DateTime, Boolean, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class TrackingNumber(Base):
    __tablename__ = "tracking_numbers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Виртуальный номер Freedom, например: "77273334455"
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    # Канал привлечения: "instagram", "facebook", "site_zk_ura", "google" и т.д.
    channel: Mapped[str] = mapped_column(String(100))
    # Описание для отображения в интерфейсе
    description: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
```

- [ ] **Шаг 1.2: Обновить `app/models/__init__.py`**

Текущее содержимое файла добавить `TrackingNumber`:

```python
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallDirection, CallResult
from app.models.tracking_number import TrackingNumber

__all__ = [
    "Lead", "LeadStatus",
    "Call", "CallDirection", "CallResult",
    "TrackingNumber",
]
```

- [ ] **Шаг 1.3: Сгенерировать Alembic миграцию**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pip install alembic sqlalchemy asyncpg pydantic pydantic-settings python-dotenv
alembic revision --autogenerate -m "add tracking_numbers table"
```

Ожидаемый результат: создан файл `app/migrations/versions/XXXX_add_tracking_numbers_table.py`.

Проверить что миграция содержит `op.create_table('tracking_numbers', ...)`.

- [ ] **Шаг 1.4: Проверить что модель импортируется корректно**

```bash
python -c "from app.models.tracking_number import TrackingNumber; print('OK:', TrackingNumber.__tablename__)"
```

Ожидаемый результат: `OK: tracking_numbers`

- [ ] **Шаг 1.5: Коммит**

```bash
git add app/models/tracking_number.py app/models/__init__.py app/migrations/versions/
git commit -m "feat: tracking_numbers model and alembic migration"
```

---

## Task 2: TrackingService + схемы

**Files:**
- Create: `app/schemas/tracking_number.py`
- Create: `app/services/tracking_service.py`
- Test: `tests/test_tracking.py`

- [ ] **Шаг 2.1: Создать `app/schemas/tracking_number.py`**

```python
from datetime import datetime
from pydantic import BaseModel


class TrackingNumberCreate(BaseModel):
    phone_number: str
    channel: str
    description: str | None = None
    is_active: bool = True


class TrackingNumberResponse(BaseModel):
    id: int
    phone_number: str
    channel: str
    description: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TrackingNumberUpdate(BaseModel):
    channel: str | None = None
    description: str | None = None
    is_active: bool | None = None
```

- [ ] **Шаг 2.2: Написать тесты ПЕРВЫМИ**

Создать `tests/test_tracking.py`:

```python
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
    """TrackingNumber создаётся с заданным номером и каналом."""
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None  # нет дубля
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
    """Дубль номера вызывает ValueError."""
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
    """lookup_channel возвращает канал для известного номера."""
    existing = make_tracking_number(phone="77273334455", channel="facebook")
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = existing
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.lookup_channel("77273334455")

    assert result == "facebook"


@pytest.mark.asyncio
async def test_lookup_by_phone_not_found(mock_db):
    """lookup_channel возвращает None для неизвестного номера."""
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.lookup_channel("77000000000")

    assert result is None


@pytest.mark.asyncio
async def test_update_tracking_number(mock_db):
    """update изменяет channel и is_active."""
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
    """list_active возвращает только активные номера."""
    tn1 = make_tracking_number("77271111111", "instagram")
    tn2 = make_tracking_number("77272222222", "facebook")

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [tn1, tn2]
    mock_db.execute.return_value = mock_result

    svc = TrackingService(mock_db)
    result = await svc.list_active()

    assert len(result) == 2
```

- [ ] **Шаг 2.3: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_tracking.py -v
```

Ожидаемый результат: `ImportError` — `app.services.tracking_service` не существует.

- [ ] **Шаг 2.4: Реализовать `app/services/tracking_service.py`**

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.tracking_number import TrackingNumber
from app.schemas.tracking_number import TrackingNumberCreate, TrackingNumberUpdate
import logging

logger = logging.getLogger(__name__)


class TrackingService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def create(self, data: TrackingNumberCreate) -> TrackingNumber:
        """Create a new tracking number. Raises ValueError if phone already exists."""
        existing = await self._get_by_phone(data.phone_number)
        if existing:
            raise ValueError(
                f"TrackingNumber {data.phone_number} already exists (id={existing.id})"
            )
        tn = TrackingNumber(
            phone_number=data.phone_number,
            channel=data.channel,
            description=data.description,
            is_active=data.is_active,
        )
        self._db.add(tn)
        await self._db.commit()
        await self._db.refresh(tn)
        logger.info(f"TrackingNumber created: {tn.phone_number} → {tn.channel}")
        return tn

    async def get(self, tracking_id: int) -> TrackingNumber | None:
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.id == tracking_id)
        )
        return result.scalar_one_or_none()

    async def list_active(self) -> list[TrackingNumber]:
        """Return all active tracking numbers."""
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.is_active == True)  # noqa: E712
        )
        return result.scalars().all()

    async def list_all(self) -> list[TrackingNumber]:
        """Return all tracking numbers (active and inactive)."""
        result = await self._db.execute(select(TrackingNumber))
        return result.scalars().all()

    async def update(
        self, tracking_id: int, data: TrackingNumberUpdate
    ) -> TrackingNumber | None:
        tn = await self.get(tracking_id)
        if not tn:
            return None
        if data.channel is not None:
            tn.channel = data.channel
        if data.description is not None:
            tn.description = data.description
        if data.is_active is not None:
            tn.is_active = data.is_active
        await self._db.commit()
        await self._db.refresh(tn)
        return tn

    async def delete(self, tracking_id: int) -> bool:
        tn = await self.get(tracking_id)
        if not tn:
            return False
        await self._db.delete(tn)
        await self._db.commit()
        return True

    async def lookup_channel(self, phone_number: str) -> str | None:
        """
        Look up the marketing channel for an inbound call number.
        Returns None if the number is not tracked.
        """
        tn = await self._get_by_phone(phone_number)
        if tn and tn.is_active:
            return tn.channel
        return None

    async def _get_by_phone(self, phone_number: str) -> TrackingNumber | None:
        result = await self._db.execute(
            select(TrackingNumber).where(TrackingNumber.phone_number == phone_number)
        )
        return result.scalar_one_or_none()
```

- [ ] **Шаг 2.5: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_tracking.py -v
```

Ожидаемый результат: 6/6 PASSED.

- [ ] **Шаг 2.6: Коммит**

```bash
git add app/schemas/tracking_number.py app/services/tracking_service.py tests/test_tracking.py
git commit -m "feat: tracking service and schemas (lookup channel by phone)"
```

---

## Task 3: Tracking CRUD API

**Files:**
- Create: `app/routers/tracking.py`
- Modify: `app/main.py`

- [ ] **Шаг 3.1: Создать `app/routers/tracking.py`**

```python
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.tracking_number import (
    TrackingNumberCreate,
    TrackingNumberResponse,
    TrackingNumberUpdate,
)
from app.services.tracking_service import TrackingService

router = APIRouter(prefix="/tracking-numbers", tags=["call-tracking"])


@router.post("/", response_model=TrackingNumberResponse, status_code=201)
async def create_tracking_number(
    data: TrackingNumberCreate, db: AsyncSession = Depends(get_db)
):
    """Add a new virtual tracking number mapped to a marketing channel."""
    svc = TrackingService(db)
    try:
        return await svc.create(data)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/", response_model=list[TrackingNumberResponse])
async def list_tracking_numbers(
    active_only: bool = True, db: AsyncSession = Depends(get_db)
):
    """List all tracking numbers. Use ?active_only=false to include inactive."""
    svc = TrackingService(db)
    if active_only:
        return await svc.list_active()
    return await svc.list_all()


@router.get("/{tracking_id}", response_model=TrackingNumberResponse)
async def get_tracking_number(tracking_id: int, db: AsyncSession = Depends(get_db)):
    svc = TrackingService(db)
    tn = await svc.get(tracking_id)
    if not tn:
        raise HTTPException(status_code=404, detail="Tracking number not found")
    return tn


@router.patch("/{tracking_id}", response_model=TrackingNumberResponse)
async def update_tracking_number(
    tracking_id: int,
    data: TrackingNumberUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update channel, description, or active status."""
    svc = TrackingService(db)
    tn = await svc.update(tracking_id, data)
    if not tn:
        raise HTTPException(status_code=404, detail="Tracking number not found")
    return tn


@router.delete("/{tracking_id}", status_code=204)
async def delete_tracking_number(tracking_id: int, db: AsyncSession = Depends(get_db)):
    svc = TrackingService(db)
    deleted = await svc.delete(tracking_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Tracking number not found")
```

- [ ] **Шаг 3.2: Подключить роутер в `app/main.py`**

Найти строку `from app.routers import leads, calls, webhooks` и заменить:

```python
from app.routers import leads, calls, webhooks, tracking
```

После `app.include_router(webhooks.router)` добавить:

```python
app.include_router(tracking.router)
```

- [ ] **Шаг 3.3: Написать API-тест для трекинга**

Добавить в `tests/test_tracking.py` следующие тесты в конец файла:

```python
# ── API тесты ───────────────────────────────────────────────────────────────
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch, AsyncMock


@pytest.fixture(autouse=False)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_api_create_tracking_number(mock_ami_lifecycle):
    from app.main import app
    with patch("app.routers.tracking.TrackingService") as MockSvc:
        tn = make_tracking_number("77273334455", "instagram")
        tn.id = 1
        from datetime import datetime, timezone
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
async def test_api_create_duplicate_returns_409(mock_ami_lifecycle):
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
async def test_api_list_tracking_numbers(mock_ami_lifecycle):
    from app.main import app
    with patch("app.routers.tracking.TrackingService") as MockSvc:
        MockSvc.return_value.list_active = AsyncMock(return_value=[])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.get("/tracking-numbers/")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
```

- [ ] **Шаг 3.4: Запустить тесты**

```bash
pytest tests/test_tracking.py -v
```

Ожидаемый результат: 9/9 PASSED.

- [ ] **Шаг 3.5: Коммит**

```bash
git add app/routers/tracking.py app/main.py tests/test_tracking.py
git commit -m "feat: tracking numbers CRUD API (create, list, update, delete)"
```

---

## Task 4: Inbound call webhook — входящий звонок создаёт лид

**Files:**
- Modify: `app/routers/webhooks.py`
- Create: `tests/test_inbound_webhook.py`

- [ ] **Шаг 4.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_inbound_webhook.py`:

```python
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch, MagicMock


@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_inbound_call_known_number_creates_lead():
    """Входящий звонок на трекинговый номер создаёт лид с каналом."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 42,
            "channel": "instagram",
            "action": "queued",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77011234567",
                "called_number": "77273334455",
                "asterisk_unique_id": "inb-001",
            })
    assert resp.status_code == 200
    assert resp.json()["channel"] == "instagram"
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_inbound_call_unknown_number_creates_lead_without_channel():
    """Входящий звонок на неизвестный номер создаёт лид без канала."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 43,
            "channel": None,
            "action": "queued",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77099999999",
                "called_number": "77000000000",
                "asterisk_unique_id": "inb-002",
            })
    assert resp.status_code == 200
    assert resp.json()["channel"] is None


@pytest.mark.asyncio
async def test_inbound_call_duplicate_returns_existing_lead():
    """Повторный входящий с того же номера возвращает существующий лид."""
    from app.main import app
    with patch("app.routers.webhooks.process_inbound_call_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.return_value = {
            "lead_id": 10,
            "channel": "facebook",
            "action": "existing_lead",
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post("/webhooks/inbound-call", json={
                "caller_number": "77011111111",
                "called_number": "77273334456",
                "asterisk_unique_id": "inb-003",
            })
    assert resp.status_code == 200
    assert resp.json()["lead_id"] == 10
```

- [ ] **Шаг 4.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_inbound_webhook.py -v
```

Ожидаемый результат: тесты падают (нет endpoint).

- [ ] **Шаг 4.3: Добавить inbound-call в `app/routers/webhooks.py`**

В конец файла `app/routers/webhooks.py` добавить:

```python
# ── ВХОДЯЩИЕ ЗВОНКИ ────────────────────────────────────────────────────────

class InboundCallPayload(BaseModel):
    caller_number: str        # номер звонящего клиента
    called_number: str        # виртуальный трекинговый номер Freedom
    asterisk_unique_id: str


async def process_inbound_call_async(
    payload: InboundCallPayload,
    db: AsyncSession,
) -> dict:
    """
    Обработать входящий звонок:
    1. Определить канал по called_number (колл-трекинг)
    2. Создать лид с тегом канала (или найти существующий)
    3. Записать входящий Call
    4. Вернуть данные для Asterisk (что делать со звонком)
    """
    from app.services.tracking_service import TrackingService
    from app.services.lead_service import LeadService
    from app.schemas.lead import LeadCreate
    from app.models.call import Call, CallDirection
    from app.utils.phone import normalize_phone

    # Нормализовать номер звонящего
    try:
        caller = normalize_phone(payload.caller_number)
    except ValueError:
        caller = payload.caller_number  # нестандартный формат — оставить как есть

    # Определить канал по трекинговому номеру
    tracking_svc = TrackingService(db)
    channel = await tracking_svc.lookup_channel(payload.called_number)

    # Создать или найти лид
    lead_svc = LeadService(db)
    lead = await lead_svc.create_lead(LeadCreate(
        phone=caller,
        source=channel,
        source_number=payload.called_number,
    ))

    # Записать входящий звонок
    call = Call(
        lead_id=lead.id,
        direction=CallDirection.INBOUND,
        asterisk_unique_id=payload.asterisk_unique_id,
    )
    db.add(call)
    await db.commit()

    action = "existing_lead" if lead.is_duplicate else "queued"
    logger.info(
        f"Inbound call: caller={caller}, channel={channel}, "
        f"lead_id={lead.id}, action={action}"
    )

    return {
        "lead_id": lead.id,
        "channel": channel,
        "action": action,
    }


@router.post("/inbound-call")
async def inbound_call_webhook(
    payload: InboundCallPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook from Asterisk: incoming call received on a tracking number.
    Called from Asterisk dialplan via AGI/ARI before routing to queue.
    """
    try:
        return await process_inbound_call_async(payload, db)
    except Exception as e:
        logger.error(f"inbound_call_webhook error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
```

- [ ] **Шаг 4.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_inbound_webhook.py -v
```

Ожидаемый результат: 3/3 PASSED.

- [ ] **Шаг 4.5: Коммит**

```bash
git add app/routers/webhooks.py tests/test_inbound_webhook.py
git commit -m "feat: inbound-call webhook (call tracking + auto lead creation)"
```

---

## Task 5: Seeding — загрузить 30 Freedom-номеров

**Files:**
- Create: `scripts/seed_tracking_numbers.py`

- [ ] **Шаг 5.1: Создать `scripts/seed_tracking_numbers.py`**

```python
"""
Загрузить 30 виртуальных трекинговых номеров Freedom в базу данных.
Использование: python scripts/seed_tracking_numbers.py

Перед запуском убедиться что:
1. PostgreSQL запущен и доступен
2. Alembic миграции применены: alembic upgrade head
3. В .env указан правильный DATABASE_URL
"""
import asyncio
import sys
import os

# Добавить корень проекта в путь
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import AsyncSessionLocal
from app.services.tracking_service import TrackingService
from app.schemas.tracking_number import TrackingNumberCreate

# Маппинг номер → канал
# Заменить номера на реальные Freedom-номера перед запуском в prod
TRACKING_NUMBERS = [
    # Сайты ЖК
    ("77010000001", "site_zk_ura",         "Сайт ЖК Ура"),
    ("77010000002", "site_zk_aurora",      "Сайт ЖК Аврора"),
    ("77010000003", "site_zk_premium",     "Сайт ЖК Премиум"),
    ("77010000004", "site_zk_central",     "Сайт ЖК Центральный"),
    ("77010000005", "site_zk_park",        "Сайт ЖК Парковый"),
    # Instagram
    ("77010000006", "instagram",           "Instagram реклама общая"),
    ("77010000007", "instagram_stories",   "Instagram Stories"),
    ("77010000008", "instagram_feed",      "Instagram Feed"),
    ("77010000009", "instagram_reels",     "Instagram Reels"),
    ("77010000010", "instagram_bio",       "Instagram Bio Link"),
    # Facebook
    ("77010000011", "facebook",            "Facebook реклама общая"),
    ("77010000012", "facebook_feed",       "Facebook Feed"),
    ("77010000013", "facebook_stories",    "Facebook Stories"),
    ("77010000014", "facebook_messenger",  "Facebook Messenger"),
    # Google
    ("77010000015", "google_search",       "Google Search Ads"),
    ("77010000016", "google_display",      "Google Display Ads"),
    ("77010000017", "google_youtube",      "YouTube реклама"),
    # Kaspi и маркетплейсы
    ("77010000018", "kaspi",               "Kaspi объявления"),
    ("77010000019", "krisha",              "Krisha.kz"),
    ("77010000020", "kolesa",              "Kolesa.kz"),
    # Офлайн
    ("77010000021", "banner_outdoor",      "Билборд наружная реклама"),
    ("77010000022", "banner_indoor",       "Реклама в лифтах/подъездах"),
    ("77010000023", "radio",               "Радио реклама"),
    ("77010000024", "tv",                  "ТВ реклама"),
    ("77010000025", "newspaper",           "Газета/журнал"),
    # Партнёрские каналы
    ("77010000026", "partner_bank",        "Партнёр: банк"),
    ("77010000027", "partner_agency",      "Партнёр: агентство"),
    ("77010000028", "referral",            "Реферальная программа"),
    # Прочее
    ("77010000029", "direct",              "Прямой звонок (без рекламы)"),
    ("77010000030", "unknown",             "Неизвестный источник"),
]


async def seed():
    print(f"Seeding {len(TRACKING_NUMBERS)} tracking numbers...")
    created = 0
    skipped = 0

    async with AsyncSessionLocal() as db:
        svc = TrackingService(db)
        for phone, channel, description in TRACKING_NUMBERS:
            try:
                await svc.create(TrackingNumberCreate(
                    phone_number=phone,
                    channel=channel,
                    description=description,
                    is_active=True,
                ))
                print(f"  ✓ {phone} → {channel}")
                created += 1
            except ValueError:
                print(f"  - {phone} already exists, skipping")
                skipped += 1

    print(f"\nDone: {created} created, {skipped} skipped.")


if __name__ == "__main__":
    asyncio.run(seed())
```

- [ ] **Шаг 5.2: Проверить что скрипт импортируется без ошибок**

```bash
cd C:\Users\shock\Desktop\telephony-platform
python -c "import scripts.seed_tracking_numbers; print('OK')"
```

Ожидаемый результат: `OK` (без ошибок импорта; реальный запуск требует PostgreSQL).

- [ ] **Шаг 5.3: Создать `scripts/__init__.py`** (пустой)

- [ ] **Шаг 5.4: Коммит**

```bash
git add scripts/
git commit -m "feat: seed script for 30 tracking numbers (Freedom virtual numbers)"
```

---

## Task 6: Итоговая проверка подпроекта 3

- [ ] **Шаг 6.1: Запустить все тесты**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pytest tests/ -v --tb=short
```

Ожидаемый результат: ВСЕ тесты PASSED.

- [ ] **Шаг 6.2: Проверить импорты**

```bash
python -c "
from app.models.tracking_number import TrackingNumber
from app.services.tracking_service import TrackingService
from app.schemas.tracking_number import TrackingNumberCreate, TrackingNumberResponse
from app.routers.tracking import router as tracking_router
from app.routers.webhooks import inbound_call_webhook
print('All imports OK')
print('TrackingNumber table:', TrackingNumber.__tablename__)
"
```

Ожидаемый результат: `All imports OK`, `TrackingNumber table: tracking_numbers`

- [ ] **Шаг 6.3: Проверить что миграция сгенерирована**

```bash
ls app/migrations/versions/
```

Ожидаемый результат: файл `XXXX_add_tracking_numbers_table.py` существует.

- [ ] **Шаг 6.4: Финальный коммит**

```bash
git add .
git status
git commit -m "feat: call tracking subproject 3 complete" --allow-empty
```

---

## Результат Подпроекта 3

После выполнения всех задач:

✅ `TrackingNumber` модель + Alembic миграция  
✅ `TrackingService`: CRUD + `lookup_channel(phone)` — ядро трекинга  
✅ CRUD API `/tracking-numbers/` — управление номерами  
✅ `POST /webhooks/inbound-call` — входящий звонок создаёт лид с каналом  
✅ Seed script — 30 виртуальных номеров под все каналы  
✅ Тесты покрывают lookup, дубли, API  

**Следующий шаг:** Подпроект 4 — Bitrix24 интеграция (кнопка звонка, двусторонняя синхронизация).
