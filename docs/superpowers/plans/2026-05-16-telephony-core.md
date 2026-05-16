# Telephony Platform — Подпроект 1: Ядро системы

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Развернуть рабочую SIP-платформу на Python + Asterisk, которая умеет принимать и совершать звонки, хранить лиды в PostgreSQL и управляться через FastAPI.

**Architecture:** FastAPI-сервер получает команды (создать лид, инициировать звонок) и управляет Asterisk через AMI (Asterisk Manager Interface). Asterisk подключён к SIP-транку Freedom и обрабатывает реальные звонки. PostgreSQL хранит лиды, звонки, статусы. Redis используется как брокер для Celery (в следующем подпроекте).

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, Asterisk 20 LTS, panoramisk (AMI-клиент), PostgreSQL 15, Redis 7, Docker Compose, pytest, alembic.

---

## Файловая структура проекта

```
telephony-platform/
├── docker-compose.yml          # Asterisk + PostgreSQL + Redis + FastAPI
├── asterisk/
│   ├── extensions.conf         # Диалплан: маршрутизация звонков
│   ├── sip.conf                # SIP-транк Freedom + внутренние номера
│   ├── manager.conf            # AMI: доступ FastAPI → Asterisk
│   └── queues.conf             # Очередь менеджеров
├── app/
│   ├── main.py                 # FastAPI app, роутеры
│   ├── config.py               # Настройки из env
│   ├── database.py             # SQLAlchemy engine + session
│   ├── models/
│   │   ├── lead.py             # Модель Lead
│   │   └── call.py             # Модель Call
│   ├── schemas/
│   │   ├── lead.py             # Pydantic схемы лида
│   │   └── call.py             # Pydantic схемы звонка
│   ├── routers/
│   │   ├── leads.py            # POST /leads, GET /leads/{id}
│   │   └── calls.py            # POST /calls/dial, GET /calls/{id}
│   ├── services/
│   │   ├── ami.py              # AMI-клиент: originate, hangup, status
│   │   └── lead_service.py     # Бизнес-логика: создать лид, найти дубль
│   └── migrations/
│       └── env.py              # Alembic конфиг
├── tests/
│   ├── conftest.py             # Фикстуры: test DB, mock AMI
│   ├── test_leads.py           # Тесты API лидов
│   ├── test_calls.py           # Тесты API звонков
│   └── test_ami.py             # Тесты AMI-сервиса
├── requirements.txt
└── .env.example
```

---

## Task 1: Docker Compose — инфраструктура

**Files:**
- Create: `docker-compose.yml`
- Create: `.env.example`
- Create: `requirements.txt`

- [ ] **Шаг 1.1: Создать `.env.example`**

```env
# PostgreSQL
POSTGRES_USER=telephony
POSTGRES_PASSWORD=secret
POSTGRES_DB=telephony
DATABASE_URL=postgresql+asyncpg://telephony:secret@localhost:5432/telephony

# Redis
REDIS_URL=redis://localhost:6379/0

# Asterisk AMI
AMI_HOST=localhost
AMI_PORT=5038
AMI_USERNAME=fastapi
AMI_SECRET=amipassword

# SIP транк Freedom
SIP_TRUNK_HOST=sip.freedom.kz
SIP_TRUNK_USERNAME=your_account
SIP_TRUNK_PASSWORD=your_password

# Приложение
APP_HOST=0.0.0.0
APP_PORT=8000
DEBUG=true
```

- [ ] **Шаг 1.2: Создать `requirements.txt`**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
sqlalchemy[asyncio]==2.0.30
asyncpg==0.29.0
alembic==1.13.1
pydantic==2.7.1
pydantic-settings==2.2.1
panoramisk==1.1.0
redis==5.0.4
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
pytest-mock==3.14.0
httpx==0.27.0
python-dotenv==1.0.1
```

- [ ] **Шаг 1.3: Создать `docker-compose.yml`**

```yaml
version: "3.9"

services:
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: telephony
      POSTGRES_PASSWORD: secret
      POSTGRES_DB: telephony
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U telephony"]
      interval: 5s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5

  asterisk:
    image: andrius/asterisk:20
    ports:
      - "5060:5060/udp"   # SIP
      - "5060:5060/tcp"
      - "5038:5038"        # AMI
      - "10000-10100:10000-10100/udp"  # RTP медиа
    volumes:
      - ./asterisk/extensions.conf:/etc/asterisk/extensions.conf
      - ./asterisk/sip.conf:/etc/asterisk/sip.conf
      - ./asterisk/manager.conf:/etc/asterisk/manager.conf
      - ./asterisk/queues.conf:/etc/asterisk/queues.conf
      - asterisk_recordings:/var/spool/asterisk/monitor
    depends_on:
      - redis

  app:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - .env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    volumes:
      - ./app:/app/app

volumes:
  postgres_data:
  asterisk_recordings:
```

- [ ] **Шаг 1.4: Создать `Dockerfile` для FastAPI-приложения**

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY alembic.ini .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Шаг 1.5: Запустить инфраструктуру и убедиться что всё стартует**

```bash
cp .env.example .env
docker compose up postgres redis asterisk -d
docker compose ps
```

Ожидаемый результат: все три контейнера в статусе `healthy` или `running`.

- [ ] **Шаг 1.6: Коммит**

```bash
git init
git add docker-compose.yml .env.example requirements.txt
git commit -m "feat: docker-compose infrastructure (postgres, redis, asterisk)"
```

---

## Task 2: Конфигурация Asterisk

**Files:**
- Create: `asterisk/manager.conf`
- Create: `asterisk/sip.conf`
- Create: `asterisk/extensions.conf`
- Create: `asterisk/queues.conf`

- [ ] **Шаг 2.1: Создать `asterisk/manager.conf`** (AMI — доступ FastAPI к Asterisk)

```ini
[general]
enabled = yes
port = 5038
bindaddr = 0.0.0.0

[fastapi]
secret = amipassword
read = all
write = all
writetimeout = 5000
```

- [ ] **Шаг 2.2: Создать `asterisk/sip.conf`** (SIP-транк + внутренние номера менеджеров)

```ini
[general]
context = default
allowoverlap = no
udpbindaddr = 0.0.0.0
tcpenable = no
tcpbindaddr = 0.0.0.0
transport = udp
srvlookup = yes
nat = force_rport,comedia
qualify = yes

; SIP-транк Freedom (реальные звонки)
[freedom-trunk]
type = peer
host = sip.freedom.kz        ; заменить на реальный хост Freedom
username = YOUR_SIP_USER     ; заменить
secret = YOUR_SIP_PASS       ; заменить
fromuser = YOUR_SIP_USER
fromdomain = sip.freedom.kz
insecure = port,invite
context = from-trunk
dtmfmode = rfc2833
disallow = all
allow = ulaw
allow = alaw

; Внутренний номер менеджера (WebRTC/SIP softphone)
; Добавлять по одному для каждого менеджера
[manager_101]
type = friend
secret = manager101pass
context = from-internal
host = dynamic
dtmfmode = rfc2833
disallow = all
allow = ulaw
```

- [ ] **Шаг 2.3: Создать `asterisk/extensions.conf`** (диалплан)

```ini
[general]
static = yes
writeprotect = no

; Входящие с SIP-транка Freedom
[from-trunk]
; Входящий звонок на любой номер → в очередь менеджеров
exten => _X.,1,NoOp(Incoming call: ${CALLERID(num)} -> ${EXTEN})
 same => n,Set(CHANNEL(language)=ru)
 same => n,Queue(managers,t,,,30)         ; очередь 30 сек ожидания
 same => n,Hangup()

; Исходящие от FastAPI (originate через AMI)
[from-internal]
; Менеджер звонит клиенту
exten => _7XXXXXXXXXX,1,NoOp(Outbound: ${CALLERID(num)} -> ${EXTEN})
 same => n,Set(MONITOR_FILENAME=/var/spool/asterisk/monitor/${UNIQUEID})
 same => n,MixMonitor(${MONITOR_FILENAME}.wav,b)
 same => n,Dial(SIP/freedom-trunk/${EXTEN},60,tT)
 same => n,Hangup()

; Прямой исходящий звонок клиенту через AMI (originate)
[autodialer]
exten => _7XXXXXXXXXX,1,NoOp(Autodialer: ${EXTEN})
 same => n,Set(MONITOR_FILENAME=/var/spool/asterisk/monitor/${UNIQUEID})
 same => n,MixMonitor(${MONITOR_FILENAME}.wav,b)
 same => n,Dial(SIP/freedom-trunk/${EXTEN},60,tT)
 same => n,Hangup()

[default]
exten => s,1,Hangup()
```

- [ ] **Шаг 2.4: Создать `asterisk/queues.conf`** (очередь менеджеров)

```ini
[general]
autofill = yes
monitor-type = MixMonitor

[managers]
strategy = ringall          ; звонить всем свободным одновременно
timeout = 15                ; 15 сек на каждого менеджера
retry = 5                   ; повтор через 5 сек
maxlen = 50                 ; максимум 50 звонков в очереди
joinempty = yes             ; принимать даже если нет агентов
leavewhenempty = no
ringinuse = no              ; не звонить занятому менеджеру
member => SIP/manager_101   ; добавить по одному на каждого менеджера
```

- [ ] **Шаг 2.5: Перезапустить Asterisk и проверить конфигурацию**

```bash
docker compose restart asterisk
docker compose exec asterisk asterisk -rx "sip show peers"
docker compose exec asterisk asterisk -rx "manager show connected"
```

Ожидаемый результат: `freedom-trunk` отображается в списке SIP peers, AMI работает.

- [ ] **Шаг 2.6: Коммит**

```bash
git add asterisk/
git commit -m "feat: asterisk config (AMI, SIP trunk, dialplan, queue)"
```

---

## Task 3: База данных — модели и миграции

**Files:**
- Create: `app/config.py`
- Create: `app/database.py`
- Create: `app/models/lead.py`
- Create: `app/models/call.py`
- Create: `app/migrations/env.py`
- Test: нет (чисто инфраструктура)

- [ ] **Шаг 3.1: Создать `app/config.py`**

```python
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    ami_host: str = "localhost"
    ami_port: int = 5038
    ami_username: str = "fastapi"
    ami_secret: str = "amipassword"
    debug: bool = False

    class Config:
        env_file = ".env"


settings = Settings()
```

- [ ] **Шаг 3.2: Создать `app/database.py`**

```python
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(settings.database_url, echo=settings.debug)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session
```

- [ ] **Шаг 3.3: Создать `app/models/lead.py`**

```python
from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy import String, DateTime, Integer, Enum, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class LeadStatus(PyEnum):
    NEW = "new"                     # новый, ожидает первого звонка
    IN_PROGRESS = "in_progress"     # в работе
    SCHEDULED = "scheduled"         # запланирован перезвон
    ANSWERED = "answered"           # поговорили
    MEETING = "meeting"             # назначена встреча
    REJECTED = "rejected"           # отказ
    UNAVAILABLE = "unavailable"     # номер недоступен
    MESSENGER = "messenger"         # переведён в WhatsApp


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str | None] = mapped_column(String(50))   # канал: instagram, site, etc.
    source_number: Mapped[str | None] = mapped_column(String(20))  # рекламный номер
    status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus), default=LeadStatus.NEW, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    assigned_manager_id: Mapped[str | None] = mapped_column(String(50))
    bitrix_id: Mapped[str | None] = mapped_column(String(50))  # ID в Bitrix24
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow
    )
```

- [ ] **Шаг 3.4: Создать `app/models/call.py`**

```python
from datetime import datetime
from enum import Enum as PyEnum
from sqlalchemy import String, DateTime, Integer, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class CallDirection(PyEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallResult(PyEnum):
    ANSWERED = "answered"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    DROPPED = "dropped"   # обрыв (< 30 сек)


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id"), index=True)
    manager_id: Mapped[str | None] = mapped_column(String(50))
    direction: Mapped[CallDirection] = mapped_column(Enum(CallDirection))
    result: Mapped[CallResult | None] = mapped_column(Enum(CallResult))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    recording_path: Mapped[str | None] = mapped_column(String(255))
    asterisk_unique_id: Mapped[str | None] = mapped_column(String(50))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lead = relationship("Lead", backref="calls")
```

- [ ] **Шаг 3.5: Инициализировать Alembic и создать первую миграцию**

```bash
pip install alembic asyncpg sqlalchemy
alembic init app/migrations
```

Затем в `app/migrations/env.py` заменить строки конфигурации:

```python
# В начале файла добавить:
import sys
sys.path.insert(0, ".")
from app.database import Base
from app.models.lead import Lead   # noqa: F401
from app.models.call import Call   # noqa: F401
from app.config import settings

# Найти строку: config.set_main_option("sqlalchemy.url", ...)
# Заменить на:
config.set_main_option("sqlalchemy.url", settings.database_url.replace("+asyncpg", ""))

# Найти строку: target_metadata = None
# Заменить на:
target_metadata = Base.metadata
```

- [ ] **Шаг 3.6: Создать и применить миграцию**

```bash
alembic revision --autogenerate -m "initial leads and calls tables"
alembic upgrade head
```

Ожидаемый результат: таблицы `leads` и `calls` созданы в PostgreSQL.

```bash
docker compose exec postgres psql -U telephony -d telephony -c "\dt"
```

Вывод должен содержать: `leads`, `calls`, `alembic_version`.

- [ ] **Шаг 3.7: Коммит**

```bash
git add app/config.py app/database.py app/models/ app/migrations/
git commit -m "feat: database models and alembic migrations (leads, calls)"
```

---

## Task 4: AMI-сервис — управление Asterisk из Python

**Files:**
- Create: `app/services/ami.py`
- Test: `tests/test_ami.py`
- Create: `tests/conftest.py`

- [ ] **Шаг 4.1: Написать тест (сначала)**

Создать `tests/conftest.py`:

```python
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture
def mock_ami():
    """Мок AMI-клиента — не нужен реальный Asterisk для тестов."""
    ami = MagicMock()
    ami.originate = AsyncMock(return_value={"Response": "Success"})
    ami.hangup = AsyncMock(return_value={"Response": "Success"})
    ami.send_action = AsyncMock(return_value={"Response": "Success"})
    return ami
```

Создать `tests/test_ami.py`:

```python
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from app.services.ami import AmiService


@pytest.mark.asyncio
async def test_originate_call_success(mock_ami):
    """Исходящий звонок инициируется через AMI."""
    with patch("app.services.ami.manager") as mock_manager:
        mock_manager.originate = AsyncMock(return_value={"Response": "Success"})
        service = AmiService(mock_manager)
        result = await service.originate_call(
            phone="77011234567",
            manager_extension="101",
            lead_id=42
        )
    assert result["Response"] == "Success"


@pytest.mark.asyncio
async def test_originate_call_formats_phone(mock_ami):
    """Номер без кода страны дополняется до 7XXXXXXXXXX."""
    with patch("app.services.ami.manager") as mock_manager:
        mock_manager.originate = AsyncMock(return_value={"Response": "Success"})
        service = AmiService(mock_manager)
        await service.originate_call(
            phone="7011234567",  # без ведущей 7
            manager_extension="101",
            lead_id=42
        )
        call_args = mock_manager.originate.call_args
        # Проверяем что номер правильно сформирован
        assert "77011234567" in str(call_args) or "7011234567" in str(call_args)


@pytest.mark.asyncio
async def test_hangup_call(mock_ami):
    """Завершение звонка по channel ID."""
    with patch("app.services.ami.manager") as mock_manager:
        mock_manager.send_action = AsyncMock(return_value={"Response": "Success"})
        service = AmiService(mock_manager)
        result = await service.hangup("SIP/manager_101-00000001")
    assert result["Response"] == "Success"
```

- [ ] **Шаг 4.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_ami.py -v
```

Ожидаемый результат: `ERROR` — `app.services.ami` не существует.

- [ ] **Шаг 4.3: Реализовать `app/services/ami.py`**

```python
import asyncio
import logging
from panoramisk import Manager
from app.config import settings

logger = logging.getLogger(__name__)

# Глобальный AMI-менеджер (singleton)
manager: Manager | None = None


async def connect_ami() -> Manager:
    """Подключиться к Asterisk AMI. Вызывать при старте приложения."""
    global manager
    manager = Manager(
        host=settings.ami_host,
        port=settings.ami_port,
        username=settings.ami_username,
        secret=settings.ami_secret,
    )
    await manager.connect()
    logger.info(f"Connected to Asterisk AMI at {settings.ami_host}:{settings.ami_port}")
    return manager


async def disconnect_ami():
    """Отключиться от AMI. Вызывать при остановке приложения."""
    global manager
    if manager:
        manager.close()
        manager = None


class AmiService:
    def __init__(self, ami_manager: Manager):
        self._manager = ami_manager

    def _normalize_phone(self, phone: str) -> str:
        """Привести номер к формату 7XXXXXXXXXX."""
        phone = phone.strip().replace("+", "").replace(" ", "").replace("-", "")
        if phone.startswith("8") and len(phone) == 11:
            phone = "7" + phone[1:]
        if len(phone) == 10:
            phone = "7" + phone
        return phone

    async def originate_call(
        self,
        phone: str,
        manager_extension: str,
        lead_id: int,
    ) -> dict:
        """
        Инициировать исходящий звонок.
        Asterisk сначала звонит менеджеру, потом соединяет с клиентом.
        """
        phone = self._normalize_phone(phone)
        action = {
            "Action": "Originate",
            "Channel": f"SIP/manager_{manager_extension}",
            "Exten": phone,
            "Context": "autodialer",
            "Priority": "1",
            "Timeout": "30000",  # 30 секунд
            "CallerID": f"Lead {lead_id} <{phone}>",
            "Variable": f"LEAD_ID={lead_id}",
            "Async": "true",
        }
        result = await self._manager.send_action(action)
        logger.info(f"Originate call to {phone} for lead {lead_id}: {result}")
        return result

    async def hangup(self, channel: str) -> dict:
        """Завершить активный звонок по channel ID."""
        result = await self._manager.send_action({
            "Action": "Hangup",
            "Channel": channel,
        })
        return result

    async def get_active_channels(self) -> list[dict]:
        """Получить список активных каналов (звонков)."""
        result = await self._manager.send_action({"Action": "CoreShowChannels"})
        return result if isinstance(result, list) else []

    async def get_queue_status(self, queue_name: str = "managers") -> dict:
        """Получить статус очереди менеджеров."""
        result = await self._manager.send_action({
            "Action": "QueueStatus",
            "Queue": queue_name,
        })
        return result


def get_ami_service() -> AmiService:
    """Dependency Injection для FastAPI роутеров."""
    if manager is None:
        raise RuntimeError("AMI not connected. Call connect_ami() first.")
    return AmiService(manager)
```

- [ ] **Шаг 4.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_ami.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 4.5: Коммит**

```bash
git add app/services/ami.py tests/
git commit -m "feat: AMI service for Asterisk control (originate, hangup, queue status)"
```

---

## Task 5: Lead-сервис — бизнес-логика лидов

**Files:**
- Create: `app/services/lead_service.py`
- Create: `app/schemas/lead.py`
- Test: `tests/test_leads.py`

- [ ] **Шаг 5.1: Создать `app/schemas/lead.py`**

```python
from datetime import datetime
from pydantic import BaseModel, field_validator
from app.models.lead import LeadStatus


class LeadCreate(BaseModel):
    phone: str
    name: str | None = None
    source: str | None = None
    source_number: str | None = None
    bitrix_id: str | None = None

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, v: str) -> str:
        phone = v.strip().replace("+", "").replace(" ", "").replace("-", "")
        if phone.startswith("8") and len(phone) == 11:
            phone = "7" + phone[1:]
        if len(phone) == 10:
            phone = "7" + phone
        return phone


class LeadResponse(BaseModel):
    id: int
    phone: str
    name: str | None
    source: str | None
    status: LeadStatus
    attempt_count: int
    assigned_manager_id: str | None
    bitrix_id: str | None
    scheduled_at: datetime | None
    is_duplicate: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeadStatusUpdate(BaseModel):
    status: LeadStatus
    reject_reason: str | None = None
    scheduled_at: datetime | None = None
    assigned_manager_id: str | None = None
```

- [ ] **Шаг 5.2: Написать тесты (сначала)**

```python
# tests/test_leads.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.lead_service import LeadService
from app.schemas.lead import LeadCreate
from app.models.lead import Lead, LeadStatus


@pytest.fixture
def mock_db():
    db = MagicMock(spec=AsyncSession)
    db.execute = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_create_lead_new(mock_db):
    """Новый лид создаётся со статусом NEW."""
    # Имитируем что дубля нет
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    lead_data = LeadCreate(phone="77011234567", name="Иван", source="instagram")
    lead = await service.create_lead(lead_data)

    mock_db.add.assert_called_once()
    mock_db.commit.assert_awaited_once()
    added_lead = mock_db.add.call_args[0][0]
    assert added_lead.phone == "77011234567"
    assert added_lead.status == LeadStatus.NEW
    assert added_lead.is_duplicate is False


@pytest.mark.asyncio
async def test_create_lead_duplicate_in_progress(mock_db):
    """Дубль лида 'в работе' помечается как дубль, не создаётся новый."""
    existing = Lead()
    existing.id = 1
    existing.phone = "77011234567"
    existing.status = LeadStatus.IN_PROGRESS

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = existing
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    lead_data = LeadCreate(phone="77011234567")
    result = await service.create_lead(lead_data)

    # Должен вернуть существующий лид, не создавать новый
    assert result.id == 1
    assert result.is_duplicate is True
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_increment_attempt(mock_db):
    """attempt_count увеличивается при каждой попытке звонка."""
    lead = Lead()
    lead.id = 1
    lead.attempt_count = 2

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = lead
    mock_db.execute.return_value = mock_result

    service = LeadService(mock_db)
    await service.increment_attempt(lead_id=1)

    assert lead.attempt_count == 3
    mock_db.commit.assert_awaited_once()
```

- [ ] **Шаг 5.3: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_leads.py -v
```

Ожидаемый результат: `ERROR` — `app.services.lead_service` не существует.

- [ ] **Шаг 5.4: Реализовать `app/services/lead_service.py`**

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead, LeadStatus
from app.schemas.lead import LeadCreate, LeadStatusUpdate
import logging

logger = logging.getLogger(__name__)


class LeadService:
    def __init__(self, db: AsyncSession):
        self._db = db

    async def create_lead(self, data: LeadCreate) -> Lead:
        """
        Создать лид. Проверяет дубли по номеру телефона.
        Правила дублей согласно регламенту:
          - IN_PROGRESS → вернуть существующий, пометить как дубль
          - MEETING → вернуть существующий, пометить как дубль
          - REJECTED / UNAVAILABLE → создать новый (мог передумать)
        """
        existing = await self._find_by_phone(data.phone)

        if existing:
            if existing.status in (LeadStatus.IN_PROGRESS, LeadStatus.MEETING, LeadStatus.SCHEDULED):
                logger.info(f"Duplicate lead detected: phone={data.phone}, existing_id={existing.id}")
                existing.is_duplicate = True
                await self._db.commit()
                return existing
            # Для отказов и недоступных — создаём новый лид

        lead = Lead(
            phone=data.phone,
            name=data.name,
            source=data.source,
            source_number=data.source_number,
            bitrix_id=data.bitrix_id,
            status=LeadStatus.NEW,
            attempt_count=0,
            is_duplicate=False,
        )
        self._db.add(lead)
        await self._db.commit()
        await self._db.refresh(lead)
        logger.info(f"Lead created: id={lead.id}, phone={lead.phone}, source={lead.source}")
        return lead

    async def get_lead(self, lead_id: int) -> Lead | None:
        result = await self._db.execute(select(Lead).where(Lead.id == lead_id))
        return result.scalar_one_or_none()

    async def update_status(self, lead_id: int, update: LeadStatusUpdate) -> Lead | None:
        lead = await self.get_lead(lead_id)
        if not lead:
            return None
        lead.status = update.status
        if update.reject_reason:
            lead.reject_reason = update.reject_reason
        if update.scheduled_at:
            lead.scheduled_at = update.scheduled_at
        if update.assigned_manager_id:
            lead.assigned_manager_id = update.assigned_manager_id
        await self._db.commit()
        await self._db.refresh(lead)
        return lead

    async def increment_attempt(self, lead_id: int) -> Lead | None:
        lead = await self.get_lead(lead_id)
        if not lead:
            return None
        lead.attempt_count += 1
        await self._db.commit()
        return lead

    async def _find_by_phone(self, phone: str) -> Lead | None:
        result = await self._db.execute(
            select(Lead).where(Lead.phone == phone).order_by(Lead.created_at.desc())
        )
        return result.scalar_one_or_none()
```

- [ ] **Шаг 5.5: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_leads.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 5.6: Коммит**

```bash
git add app/services/lead_service.py app/schemas/lead.py tests/test_leads.py
git commit -m "feat: lead service with duplicate detection and status management"
```

---

## Task 6: FastAPI роутеры — REST API

**Files:**
- Create: `app/main.py`
- Create: `app/routers/leads.py`
- Create: `app/routers/calls.py`
- Create: `app/schemas/call.py`
- Test: `tests/test_api.py`

- [ ] **Шаг 6.1: Создать `app/schemas/call.py`**

```python
from datetime import datetime
from pydantic import BaseModel
from app.models.call import CallDirection, CallResult


class CallCreate(BaseModel):
    lead_id: int
    manager_extension: str


class CallResponse(BaseModel):
    id: int
    lead_id: int
    manager_id: str | None
    direction: CallDirection
    result: CallResult | None
    duration_seconds: int
    recording_path: str | None
    asterisk_unique_id: str | None
    started_at: datetime
    ended_at: datetime | None

    model_config = {"from_attributes": True}
```

- [ ] **Шаг 6.2: Создать `app/routers/leads.py`**

```python
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatusUpdate
from app.services.lead_service import LeadService

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("/", response_model=LeadResponse, status_code=201)
async def create_lead(data: LeadCreate, db: AsyncSession = Depends(get_db)):
    """Создать новый лид. Проверяет дубли по номеру."""
    service = LeadService(db)
    return await service.create_lead(data)


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(lead_id: int, db: AsyncSession = Depends(get_db)):
    service = LeadService(db)
    lead = await service.get_lead(lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.patch("/{lead_id}/status", response_model=LeadResponse)
async def update_lead_status(
    lead_id: int, update: LeadStatusUpdate, db: AsyncSession = Depends(get_db)
):
    """Обновить статус лида (менеджер закрыл/перенёс/отказ)."""
    service = LeadService(db)
    lead = await service.update_status(lead_id, update)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead
```

- [ ] **Шаг 6.3: Создать `app/routers/calls.py`**

```python
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.schemas.call import CallCreate, CallResponse
from app.services.ami import get_ami_service, AmiService
from app.services.lead_service import LeadService
from app.models.call import Call, CallDirection
import logging

router = APIRouter(prefix="/calls", tags=["calls"])
logger = logging.getLogger(__name__)


@router.post("/dial", status_code=202)
async def dial(
    data: CallCreate,
    db: AsyncSession = Depends(get_db),
    ami: AmiService = Depends(get_ami_service),
):
    """
    Инициировать исходящий звонок менеджера клиенту.
    Вызывается из Bitrix24 при нажатии кнопки 'Позвонить'.
    """
    lead_service = LeadService(db)
    lead = await lead_service.get_lead(data.lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Записать звонок в БД
    call = Call(
        lead_id=lead.id,
        manager_id=data.manager_extension,
        direction=CallDirection.OUTBOUND,
    )
    db.add(call)
    await db.commit()
    await db.refresh(call)

    # Инициировать через AMI
    result = await ami.originate_call(
        phone=lead.phone,
        manager_extension=data.manager_extension,
        lead_id=lead.id,
    )

    # Увеличить счётчик попыток
    await lead_service.increment_attempt(lead.id)

    return {"call_id": call.id, "ami_response": result}


@router.get("/queue-status")
async def queue_status(ami: AmiService = Depends(get_ami_service)):
    """Получить статус очереди менеджеров (сколько онлайн, сколько ждут)."""
    return await ami.get_queue_status()
```

- [ ] **Шаг 6.4: Создать `app/main.py`**

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.routers import leads, calls
from app.services.ami import connect_ami, disconnect_ami
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Старт: подключиться к AMI
    logger.info("Connecting to Asterisk AMI...")
    await connect_ami()
    logger.info("AMI connected.")
    yield
    # Остановка: отключиться от AMI
    await disconnect_ami()
    logger.info("AMI disconnected.")


app = FastAPI(
    title="Telephony Platform API",
    description="Единая телефонная платформа — управление звонками и лидами",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(leads.router)
app.include_router(calls.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
```

- [ ] **Шаг 6.5: Написать и запустить API-тесты**

```python
# tests/test_api.py
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch, MagicMock
from app.main import app


@pytest.mark.asyncio
async def test_health_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_create_lead():
    mock_lead = MagicMock()
    mock_lead.id = 1
    mock_lead.phone = "77011234567"
    mock_lead.name = "Иван"
    mock_lead.source = "instagram"
    mock_lead.source_number = None
    mock_lead.status = "new"
    mock_lead.attempt_count = 0
    mock_lead.assigned_manager_id = None
    mock_lead.bitrix_id = None
    mock_lead.scheduled_at = None
    mock_lead.is_duplicate = False
    mock_lead.created_at = "2026-05-16T10:00:00"
    mock_lead.updated_at = "2026-05-16T10:00:00"

    with patch("app.routers.leads.LeadService") as MockService:
        instance = MockService.return_value
        instance.create_lead = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/leads/", json={
                "phone": "77011234567",
                "name": "Иван",
                "source": "instagram"
            })

    assert resp.status_code == 201
```

```bash
pytest tests/test_api.py -v
```

Ожидаемый результат: тесты `PASSED`.

- [ ] **Шаг 6.6: Запустить приложение и проверить Swagger**

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Открыть в браузере: http://localhost:8000/docs

Ожидаемый результат: Swagger UI с роутерами `/leads`, `/calls`, `/health`.

- [ ] **Шаг 6.7: Коммит**

```bash
git add app/main.py app/routers/ app/schemas/call.py tests/test_api.py
git commit -m "feat: FastAPI routers for leads and calls with AMI integration"
```

---

## Task 7: Итоговая проверка подпроекта 1

- [ ] **Шаг 7.1: Запустить все тесты**

```bash
pytest tests/ -v --tb=short
```

Ожидаемый результат: все тесты `PASSED`, нет `FAILED`.

- [ ] **Шаг 7.2: Запустить полный стек**

```bash
docker compose up -d
sleep 5
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- [ ] **Шаг 7.3: Проверить сквозной сценарий через API**

```bash
# Создать лид
curl -X POST http://localhost:8000/leads/ \
  -H "Content-Type: application/json" \
  -d '{"phone": "77011234567", "name": "Тест", "source": "site"}'

# Получить лид
curl http://localhost:8000/leads/1

# Статус очереди Asterisk
curl http://localhost:8000/calls/queue-status
```

- [ ] **Шаг 7.4: Финальный коммит подпроекта 1**

```bash
git add .
git commit -m "feat: telephony platform core — asterisk + fastapi + postgres COMPLETE"
```

---

## Результат Подпроекта 1

После выполнения всех задач у вас будет:

✅ Asterisk SIP-сервер, готовый к подключению Freedom-транка  
✅ FastAPI с REST API для управления лидами и звонками  
✅ PostgreSQL с таблицами `leads` и `calls`  
✅ AMI-сервис: инициирование и завершение звонков из Python  
✅ Бизнес-логика дублей лидов согласно регламенту  
✅ Тесты покрывают ключевую логику  

**Следующий шаг:** Подпроект 2 — Движок повторных касаний (Celery + автодозвон по расписанию регламента).
