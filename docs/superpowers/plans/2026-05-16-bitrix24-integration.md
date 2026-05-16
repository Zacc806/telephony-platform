# Telephony Platform — Подпроект 4: Bitrix24 Интеграция

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Реализовать двустороннюю интеграцию с Bitrix24 — менеджер нажимает кнопку "Позвонить" в Bitrix и система автоматически набирает клиента, а после звонка статус, длительность и запись синхронизируются обратно в Bitrix CRM.

**Architecture:** `BitrixClient` — тонкий HTTP-клиент к Bitrix24 REST API. `BitrixSyncService` содержит бизнес-логику синхронизации лидов и звонков. Вебхук `POST /webhooks/bitrix` принимает события из Bitrix (нажатие кнопки звонка, создание лида). После завершения звонка Celery task `sync_call_to_bitrix` фиксирует результат через Telephony API Bitrix24. Новые лиды, созданные платформой, зеркалятся в CRM Bitrix.

**Tech Stack:** httpx (async HTTP), существующий стек (FastAPI, SQLAlchemy, Celery). Новых зависимостей нет — httpx уже в requirements.txt.

---

## Файловая структура

```
app/
├── clients/
│   ├── __init__.py
│   └── bitrix.py                  # HTTP-клиент к Bitrix24 REST API
├── services/
│   └── bitrix_sync_service.py     # Логика: sync lead, sync call start/finish
├── tasks/
│   └── sync_tasks.py              # Celery tasks: sync_call_to_bitrix, sync_lead_to_bitrix
├── routers/
│   └── webhooks.py                # MODIFY: добавить POST /webhooks/bitrix
├── config.py                      # MODIFY: добавить bitrix_ поля
tests/
├── test_bitrix_client.py
├── test_bitrix_sync.py
└── test_bitrix_webhook.py
```

**Изменяемые файлы:**
- `app/config.py` — добавить `bitrix_webhook_url`, `bitrix_user_id`
- `app/worker.py` — добавить `app.tasks.sync_tasks` в include
- `app/routers/webhooks.py` — добавить Bitrix webhook endpoint
- `.env.example` — добавить Bitrix переменные

---

## Task 1: BitrixClient — HTTP-клиент

**Files:**
- Create: `app/clients/__init__.py`
- Create: `app/clients/bitrix.py`
- Test: `tests/test_bitrix_client.py`

- [ ] **Шаг 1.1: Добавить Bitrix поля в `app/config.py`**

В класс `Settings` добавить новые поля после `debug`:

```python
    # Bitrix24 интеграция
    # Формат: https://your-domain.bitrix24.ru/rest/1/webhook_token/
    bitrix_webhook_url: str = ""
    bitrix_user_id: str = "1"
```

- [ ] **Шаг 1.2: Обновить `.env.example`**

Добавить в конец файла `.env.example`:

```env
# Bitrix24 интеграция
# Создать входящий вебхук в Bitrix24: Приложения → Вебхуки → Входящий вебхук
BITRIX_WEBHOOK_URL=https://your-domain.bitrix24.ru/rest/1/your_webhook_token/
BITRIX_USER_ID=1
```

- [ ] **Шаг 1.3: Написать тесты ПЕРВЫМИ**

Создать `tests/test_bitrix_client.py`:

```python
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
    call_args = mock_api.call_args[0]
    assert call_args[0] == "telephony.externalcall.register"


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
    call_args = mock_api.call_args[0]
    assert call_args[0] == "telephony.externalcall.finish"


@pytest.mark.asyncio
async def test_update_lead_status(client):
    """update_lead updates CRM lead fields."""
    with patch.object(client, "call_api", new_callable=AsyncMock) as mock_api:
        mock_api.return_value = True
        await client.update_lead(bitrix_id="100", fields={"STATUS_ID": "IN_PROCESS"})
    mock_api.assert_awaited_once()
    call_args = mock_api.call_args[0]
    assert call_args[0] == "crm.lead.update"
```

- [ ] **Шаг 1.4: Запустить тесты — убедиться что падают**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pytest tests/test_bitrix_client.py -v
```

Ожидаемый результат: `ImportError` — `app.clients.bitrix` не существует.

- [ ] **Шаг 1.5: Создать `app/clients/__init__.py`** (пустой)

- [ ] **Шаг 1.6: Создать `app/clients/bitrix.py`**

```python
import logging
import httpx

logger = logging.getLogger(__name__)

# Коды результата звонка для Bitrix24 Telephony API
CALL_STATUS_ANSWERED = "200"    # Отвечен
CALL_STATUS_NO_ANSWER = "304"   # Нет ответа
CALL_STATUS_BUSY = "486"        # Занято
CALL_STATUS_FAILED = "603"      # Отклонён/ошибка


class BitrixClient:
    """
    Async HTTP client for Bitrix24 REST API.
    Uses incoming webhook authentication.
    Docs: https://dev.1c-bitrix.ru/rest_help/
    """

    def __init__(self, webhook_url: str):
        """
        webhook_url: Full incoming webhook URL from Bitrix24.
        Format: https://your-domain.bitrix24.ru/rest/USER_ID/WEBHOOK_TOKEN/
        """
        self._webhook_url = webhook_url.rstrip("/") + "/"
        self._http = httpx.AsyncClient(timeout=10.0)

    async def call_api(self, method: str, params: dict) -> dict:
        """
        Call a Bitrix24 REST API method.
        Returns the 'result' field from the response.
        Raises httpx.HTTPStatusError on HTTP errors.
        """
        url = f"{self._webhook_url}{method}"
        response = await self._http.post(url, json=params)
        response.raise_for_status()
        data = response.json()
        logger.debug(f"Bitrix API {method}: {data}")
        return data.get("result", data)

    async def register_call(
        self,
        user_id: str,
        phone: str,
        crm_entity_id: str,
        crm_entity_type: str = "LEAD",
    ) -> str:
        """
        Register an outbound call in Bitrix24 Telephony.
        Returns the Bitrix24 CALL_ID for subsequent finish/attach calls.
        """
        result = await self.call_api("telephony.externalcall.register", {
            "USER_ID": user_id,
            "PHONE_NUMBER": phone,
            "TYPE": 1,                          # 1 = outbound
            "CRM_ENTITY_TYPE": crm_entity_type,
            "CRM_ENTITY_ID": crm_entity_id,
            "SHOW": 1,                          # show popup in Bitrix UI
        })
        call_id = result.get("CALL_ID", "")
        logger.info(f"Bitrix call registered: {call_id} for {crm_entity_type}/{crm_entity_id}")
        return call_id

    async def finish_call(
        self,
        call_id: str,
        user_id: str,
        duration: int,
        status_code: str = CALL_STATUS_ANSWERED,
    ) -> dict:
        """
        Mark a call as finished in Bitrix24.
        status_code: use CALL_STATUS_* constants.
        duration: seconds.
        """
        result = await self.call_api("telephony.externalcall.finish", {
            "CALL_ID": call_id,
            "USER_ID": user_id,
            "DURATION": duration,
            "STATUS_CODE": status_code,
        })
        logger.info(f"Bitrix call finished: {call_id}, duration={duration}s, status={status_code}")
        return result

    async def attach_recording(
        self,
        call_id: str,
        recording_url: str,
    ) -> dict:
        """Attach a call recording URL to a Bitrix24 call."""
        result = await self.call_api("telephony.externalcall.attachrecord", {
            "CALL_ID": call_id,
            "RECORD_URL": recording_url,
        })
        logger.info(f"Bitrix recording attached to call {call_id}")
        return result

    async def update_lead(self, bitrix_id: str, fields: dict) -> bool:
        """
        Update a CRM Lead in Bitrix24.
        fields: dict of CRM lead fields to update.
        """
        result = await self.call_api("crm.lead.update", {
            "ID": bitrix_id,
            "FIELDS": fields,
        })
        logger.info(f"Bitrix lead {bitrix_id} updated: {fields}")
        return bool(result)

    async def create_lead(self, fields: dict) -> str:
        """
        Create a new CRM Lead in Bitrix24.
        Returns the new lead's Bitrix24 ID as string.
        """
        result = await self.call_api("crm.lead.add", {
            "FIELDS": fields,
        })
        bitrix_id = str(result)
        logger.info(f"Bitrix lead created: id={bitrix_id}")
        return bitrix_id

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._http.aclose()
```

- [ ] **Шаг 1.7: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_bitrix_client.py -v
```

Ожидаемый результат: 5/5 PASSED.

- [ ] **Шаг 1.8: Коммит**

```bash
git add app/clients/ app/config.py .env.example tests/test_bitrix_client.py
git commit -m "feat: bitrix24 HTTP client (register/finish call, update lead)"
```

---

## Task 2: BitrixSyncService — бизнес-логика синхронизации

**Files:**
- Create: `app/services/bitrix_sync_service.py`
- Test: `tests/test_bitrix_sync.py`

- [ ] **Шаг 2.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_bitrix_sync.py`:

```python
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
from app.services.bitrix_sync_service import BitrixSyncService
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult, CallDirection
from app.clients.bitrix import CALL_STATUS_ANSWERED, CALL_STATUS_NO_ANSWER


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


@pytest.fixture
def mock_bitrix():
    client = MagicMock()
    client.register_call = AsyncMock(return_value="bitrix_call_001")
    client.finish_call = AsyncMock(return_value={"ID": "100"})
    client.attach_recording = AsyncMock(return_value={"ID": "100"})
    client.update_lead = AsyncMock(return_value=True)
    client.create_lead = AsyncMock(return_value="555")
    return client


def make_lead(bitrix_id: str = "100") -> Lead:
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.name = "Иван"
    lead.source = "instagram"
    lead.bitrix_id = bitrix_id
    lead.status = LeadStatus.IN_PROGRESS
    return lead


def make_call(result=CallResult.ANSWERED, duration=120) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    call.duration_seconds = duration
    call.manager_id = "101"
    call.recording_path = None
    return call


@pytest.mark.asyncio
async def test_sync_call_start_registers_in_bitrix(mock_db, mock_bitrix):
    """sync_call_start registers outbound call in Bitrix and returns call_id."""
    lead = make_lead()
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    bitrix_call_id = await svc.sync_call_start(lead=lead, manager_extension="101")

    assert bitrix_call_id == "bitrix_call_001"
    mock_bitrix.register_call.assert_awaited_once_with(
        user_id="1",
        phone="77011234567",
        crm_entity_id="100",
    )


@pytest.mark.asyncio
async def test_sync_call_start_skips_if_no_bitrix_id(mock_db, mock_bitrix):
    """sync_call_start returns None and skips if lead has no Bitrix ID."""
    lead = make_lead(bitrix_id=None)
    lead.bitrix_id = None
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    result = await svc.sync_call_start(lead=lead, manager_extension="101")

    assert result is None
    mock_bitrix.register_call.assert_not_called()


@pytest.mark.asyncio
async def test_sync_call_finish_answered(mock_db, mock_bitrix):
    """sync_call_finish with ANSWERED sends status 200 to Bitrix."""
    call = make_call(result=CallResult.ANSWERED, duration=95)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.sync_call_finish(bitrix_call_id="call_001", call=call)

    mock_bitrix.finish_call.assert_awaited_once_with(
        call_id="call_001",
        user_id="1",
        duration=95,
        status_code=CALL_STATUS_ANSWERED,
    )


@pytest.mark.asyncio
async def test_sync_call_finish_no_answer(mock_db, mock_bitrix):
    """sync_call_finish with NO_ANSWER sends status 304 to Bitrix."""
    call = make_call(result=CallResult.NO_ANSWER, duration=0)
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.sync_call_finish(bitrix_call_id="call_002", call=call)

    mock_bitrix.finish_call.assert_awaited_once_with(
        call_id="call_002",
        user_id="1",
        duration=0,
        status_code=CALL_STATUS_NO_ANSWER,
    )


@pytest.mark.asyncio
async def test_push_lead_to_bitrix_creates_if_no_id(mock_db, mock_bitrix):
    """push_lead_to_bitrix creates new Bitrix lead when bitrix_id is absent."""
    lead = make_lead(bitrix_id=None)
    lead.bitrix_id = None
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.push_lead_to_bitrix(lead)

    mock_bitrix.create_lead.assert_awaited_once()
    assert lead.bitrix_id == "555"


@pytest.mark.asyncio
async def test_push_lead_to_bitrix_updates_if_id_exists(mock_db, mock_bitrix):
    """push_lead_to_bitrix updates existing lead when bitrix_id is present."""
    lead = make_lead(bitrix_id="100")
    svc = BitrixSyncService(mock_db, mock_bitrix, user_id="1")
    await svc.push_lead_to_bitrix(lead)

    mock_bitrix.update_lead.assert_awaited_once()
    mock_bitrix.create_lead.assert_not_called()
```

- [ ] **Шаг 2.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_bitrix_sync.py -v
```

Ожидаемый результат: `ImportError`.

- [ ] **Шаг 2.3: Реализовать `app/services/bitrix_sync_service.py`**

```python
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from app.clients.bitrix import (
    BitrixClient,
    CALL_STATUS_ANSWERED,
    CALL_STATUS_NO_ANSWER,
    CALL_STATUS_BUSY,
    CALL_STATUS_FAILED,
)
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult

logger = logging.getLogger(__name__)

# Map our CallResult enum → Bitrix status codes
RESULT_TO_BITRIX_STATUS = {
    CallResult.ANSWERED: CALL_STATUS_ANSWERED,
    CallResult.NO_ANSWER: CALL_STATUS_NO_ANSWER,
    CallResult.BUSY: CALL_STATUS_BUSY,
    CallResult.FAILED: CALL_STATUS_FAILED,
    CallResult.DROPPED: CALL_STATUS_NO_ANSWER,  # treat dropped as no answer
}

# Map our LeadStatus → Bitrix CRM STATUS_ID
STATUS_TO_BITRIX = {
    LeadStatus.NEW: "NEW",
    LeadStatus.IN_PROGRESS: "IN_PROCESS",
    LeadStatus.ANSWERED: "IN_PROCESS",
    LeadStatus.MEETING: "CONVERTED",
    LeadStatus.REJECTED: "JUNK",
    LeadStatus.UNAVAILABLE: "JUNK",
    LeadStatus.MESSENGER: "IN_PROCESS",
    LeadStatus.SCHEDULED: "IN_PROCESS",
}


class BitrixSyncService:
    """
    Business logic for syncing leads and calls between our platform and Bitrix24.
    Requires BitrixClient to be connected.
    """

    def __init__(self, db: AsyncSession, bitrix: BitrixClient, user_id: str):
        self._db = db
        self._bitrix = bitrix
        self._user_id = user_id

    async def sync_call_start(
        self, lead: Lead, manager_extension: str
    ) -> str | None:
        """
        Register an outbound call start in Bitrix24.
        Returns Bitrix24 CALL_ID, or None if lead has no Bitrix ID.
        """
        if not lead.bitrix_id:
            logger.debug(
                f"sync_call_start: lead {lead.id} has no bitrix_id, skipping"
            )
            return None

        bitrix_call_id = await self._bitrix.register_call(
            user_id=self._user_id,
            phone=lead.phone,
            crm_entity_id=lead.bitrix_id,
        )
        return bitrix_call_id

    async def sync_call_finish(
        self,
        bitrix_call_id: str,
        call: Call,
        recording_url: str | None = None,
    ) -> None:
        """
        Register call completion in Bitrix24.
        Optionally attach recording URL.
        """
        status_code = RESULT_TO_BITRIX_STATUS.get(
            call.result, CALL_STATUS_NO_ANSWER
        )
        await self._bitrix.finish_call(
            call_id=bitrix_call_id,
            user_id=self._user_id,
            duration=call.duration_seconds,
            status_code=status_code,
        )
        if recording_url:
            await self._bitrix.attach_recording(
                call_id=bitrix_call_id,
                recording_url=recording_url,
            )

    async def push_lead_to_bitrix(self, lead: Lead) -> None:
        """
        Create or update a CRM Lead in Bitrix24.
        If lead.bitrix_id is None, creates and stores the new ID on the lead.
        """
        fields = {
            "NAME": lead.name or lead.phone,
            "PHONE": [{"VALUE": lead.phone, "VALUE_TYPE": "WORK"}],
            "SOURCE_ID": lead.source or "OTHER",
            "STATUS_ID": STATUS_TO_BITRIX.get(lead.status, "NEW"),
            "COMMENTS": f"Source number: {lead.source_number}" if lead.source_number else "",
        }

        if not lead.bitrix_id:
            bitrix_id = await self._bitrix.create_lead(fields)
            lead.bitrix_id = bitrix_id
            await self._db.commit()
            logger.info(f"Lead {lead.id} created in Bitrix as id={bitrix_id}")
        else:
            await self._bitrix.update_lead(lead.bitrix_id, fields)
            logger.info(f"Lead {lead.id} (Bitrix {lead.bitrix_id}) updated")
```

- [ ] **Шаг 2.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_bitrix_sync.py -v
```

Ожидаемый результат: 6/6 PASSED.

- [ ] **Шаг 2.5: Коммит**

```bash
git add app/services/bitrix_sync_service.py tests/test_bitrix_sync.py
git commit -m "feat: bitrix sync service (call start/finish, lead push)"
```

---

## Task 3: Celery tasks для синхронизации + worker обновление

**Files:**
- Create: `app/tasks/sync_tasks.py`
- Modify: `app/worker.py`

- [ ] **Шаг 3.1: Добавить `app.tasks.sync_tasks` в worker include**

В `app/worker.py` найти:
```python
    include=[
        "app.tasks.call_tasks",
        "app.tasks.notification_tasks",
    ],
```

Заменить на:
```python
    include=[
        "app.tasks.call_tasks",
        "app.tasks.notification_tasks",
        "app.tasks.sync_tasks",
    ],
```

- [ ] **Шаг 3.2: Создать `app/tasks/sync_tasks.py`**

```python
import asyncio
import logging
from app.worker import celery_app
from app.database import AsyncSessionLocal
from app.config import settings

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.sync_tasks.sync_call_to_bitrix",
    max_retries=3,
    default_retry_delay=60,
    bind=True,
)
def sync_call_to_bitrix(
    self,
    call_id: int,
    bitrix_call_id: str,
    recording_url: str | None = None,
) -> None:
    """
    Celery task: sync completed call result to Bitrix24.
    Called after webhook processes call result.
    """
    async def _sync():
        from sqlalchemy import select
        from app.models.call import Call
        from app.clients.bitrix import BitrixClient
        from app.services.bitrix_sync_service import BitrixSyncService

        if not settings.bitrix_webhook_url:
            logger.info("Bitrix webhook URL not configured, skipping sync")
            return

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Call).where(Call.id == call_id))
            call = result.scalar_one_or_none()
            if not call:
                logger.warning(f"sync_call_to_bitrix: call {call_id} not found")
                return

            bitrix = BitrixClient(settings.bitrix_webhook_url)
            try:
                svc = BitrixSyncService(db, bitrix, settings.bitrix_user_id)
                await svc.sync_call_finish(
                    bitrix_call_id=bitrix_call_id,
                    call=call,
                    recording_url=recording_url,
                )
            finally:
                await bitrix.close()

    try:
        _run_async(_sync())
    except Exception as exc:
        logger.error(f"sync_call_to_bitrix failed: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.sync_tasks.push_lead_to_bitrix",
    max_retries=3,
    default_retry_delay=60,
    bind=True,
)
def push_lead_to_bitrix(self, lead_id: int) -> None:
    """
    Celery task: create or update a lead in Bitrix24 CRM.
    Called when a new lead is created in our platform.
    """
    async def _push():
        from sqlalchemy import select
        from app.models.lead import Lead
        from app.clients.bitrix import BitrixClient
        from app.services.bitrix_sync_service import BitrixSyncService

        if not settings.bitrix_webhook_url:
            logger.info("Bitrix webhook URL not configured, skipping push")
            return

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            if not lead:
                logger.warning(f"push_lead_to_bitrix: lead {lead_id} not found")
                return

            bitrix = BitrixClient(settings.bitrix_webhook_url)
            try:
                svc = BitrixSyncService(db, bitrix, settings.bitrix_user_id)
                await svc.push_lead_to_bitrix(lead)
            finally:
                await bitrix.close()

    try:
        _run_async(_push())
    except Exception as exc:
        logger.error(f"push_lead_to_bitrix failed: {exc}")
        raise self.retry(exc=exc)
```

- [ ] **Шаг 3.3: Проверить что задачи регистрируются**

```bash
cd C:\Users\shock\Desktop\telephony-platform
python -c "
from app.worker import celery_app
from app.tasks.sync_tasks import sync_call_to_bitrix, push_lead_to_bitrix
tasks = [t for t in celery_app.tasks if t.startswith('app.')]
print('Registered tasks:')
for t in sorted(tasks): print(f'  {t}')
assert 'app.tasks.sync_tasks.sync_call_to_bitrix' in tasks
assert 'app.tasks.sync_tasks.push_lead_to_bitrix' in tasks
print('PASS')
"
```

Ожидаемый результат: оба `sync_tasks` в списке, `PASS`.

- [ ] **Шаг 3.4: Коммит**

```bash
git add app/tasks/sync_tasks.py app/worker.py
git commit -m "feat: celery tasks for bitrix24 sync (call finish, lead push)"
```

---

## Task 4: Webhook от Bitrix — кнопка "Позвонить"

**Files:**
- Modify: `app/routers/webhooks.py`
- Create: `tests/test_bitrix_webhook.py`

- [ ] **Шаг 4.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_bitrix_webhook.py`:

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
async def test_bitrix_lead_created_event_creates_local_lead():
    """New lead created in Bitrix triggers local lead creation."""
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
```

- [ ] **Шаг 4.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_bitrix_webhook.py -v
```

Ожидаемый результат: тесты падают (нет endpoint).

- [ ] **Шаг 4.3: Добавить Bitrix webhook в `app/routers/webhooks.py`**

В конец файла добавить:

```python
# ── BITRIX24 EVENTS ────────────────────────────────────────────────────────


class BitrixEventPayload(BaseModel):
    event: str
    data: dict = {}
    auth: dict = {}


async def handle_bitrix_event_async(
    payload: BitrixEventPayload,
    db: AsyncSession,
) -> dict:
    """
    Handle incoming events from Bitrix24.

    Supported events:
    - ONCRMLEADCALLADD: manager clicked Call button → trigger dial_lead
    - ONCRMLEADADD: new lead created in Bitrix → create local lead
    Other events are gracefully ignored.
    """
    from app.tasks.call_tasks import dial_lead
    from app.tasks.sync_tasks import push_lead_to_bitrix
    from app.services.lead_service import LeadService
    from app.schemas.lead import LeadCreate

    event = payload.event
    fields = payload.data.get("FIELDS", {})

    if event == "ONCRMLEADCALLADD":
        # Manager pressed Call button in Bitrix
        lead_bitrix_id = fields.get("LEAD_ID")
        phone = fields.get("PHONE")
        manager_id = fields.get("MANAGER_ID", "101")

        if phone and lead_bitrix_id:
            # Find lead by bitrix_id or create from phone
            from sqlalchemy import select
            from app.models.lead import Lead
            result = await db.execute(
                select(Lead).where(Lead.bitrix_id == lead_bitrix_id)
            )
            lead = result.scalar_one_or_none()

            if not lead:
                # Lead exists in Bitrix but not locally — create it
                lead_svc = LeadService(db)
                lead = await lead_svc.create_lead(LeadCreate(
                    phone=phone,
                    bitrix_id=lead_bitrix_id,
                ))

            dial_lead.apply_async(
                kwargs={"lead_id": lead.id, "manager_extension": manager_id},
                countdown=0,
            )
            logger.info(
                f"Bitrix call button: lead={lead.id} "
                f"(bitrix={lead_bitrix_id}), manager={manager_id}"
            )
            return {"status": "ok", "action": "dial_queued", "lead_id": lead.id}

    elif event == "ONCRMLEADADD":
        # New lead created in Bitrix → sync locally
        bitrix_id = str(fields.get("ID", ""))
        name = fields.get("NAME", "")
        phone_list = fields.get("PHONE", [])
        phone = phone_list[0].get("VALUE", "") if phone_list else ""
        source = fields.get("SOURCE_ID", "bitrix")

        if phone and bitrix_id:
            lead_svc = LeadService(db)
            try:
                lead = await lead_svc.create_lead(LeadCreate(
                    phone=phone,
                    name=name,
                    source=source,
                    bitrix_id=bitrix_id,
                ))
                logger.info(f"Bitrix ONCRMLEADADD: local lead {lead.id} created")
                return {"status": "ok", "action": "lead_synced", "lead_id": lead.id}
            except Exception as e:
                logger.warning(f"ONCRMLEADADD sync failed: {e}")
                return {"status": "ok", "action": "lead_sync_failed"}

    # Gracefully ignore unknown events
    logger.debug(f"Bitrix event ignored: {event}")
    return {"status": "ok", "action": "ignored"}


@router.post("/bitrix")
async def bitrix_webhook(
    payload: BitrixEventPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Webhook receiver for Bitrix24 events.
    Register this URL in Bitrix24: Applications → Webhooks → Outgoing webhook.
    Always returns 200 so Bitrix stops retrying.
    """
    try:
        return await handle_bitrix_event_async(payload, db)
    except Exception as e:
        logger.error(f"bitrix_webhook error: {e}")
        # Return 200 to prevent Bitrix from retrying on our errors
        return {"status": "error", "detail": str(e)}
```

- [ ] **Шаг 4.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_bitrix_webhook.py -v
```

Ожидаемый результат: 3/3 PASSED.

- [ ] **Шаг 4.5: Коммит**

```bash
git add app/routers/webhooks.py tests/test_bitrix_webhook.py
git commit -m "feat: bitrix24 webhook (call button trigger, lead sync)"
```

---

## Task 5: Интеграция — авто-пуш лида в Bitrix + sync после звонка

**Files:**
- Modify: `app/routers/leads.py` — пушить лид в Bitrix при создании
- Modify: `app/routers/webhooks.py` — добавить sync_call_to_bitrix после обработки результата

- [ ] **Шаг 5.1: Обновить `app/routers/leads.py` — пуш лида в Bitrix**

В `app/routers/leads.py` после строки `from app.tasks.call_tasks import dial_lead` добавить:

```python
from app.tasks.sync_tasks import push_lead_to_bitrix
```

В endpoint `create_lead` после `dial_lead.apply_async(...)` добавить:

```python
    # Синхронизировать новый лид с Bitrix24 (если не дубль)
    if not lead.is_duplicate:
        push_lead_to_bitrix.apply_async(
            kwargs={"lead_id": lead.id},
            countdown=2,  # небольшая задержка после создания
        )
```

- [ ] **Шаг 5.2: Обновить `process_call_result_async` в `app/routers/webhooks.py`**

В функции `process_call_result_async`, после блока `if action.send_whatsapp:` (в конце функции, перед `return`), добавить:

```python
    # Синхронизировать результат звонка с Bitrix24
    from app.tasks.sync_tasks import sync_call_to_bitrix
    bitrix_call_id = getattr(call, "bitrix_call_id", None)
    if bitrix_call_id:
        sync_call_to_bitrix.apply_async(
            kwargs={
                "call_id": call.id,
                "bitrix_call_id": bitrix_call_id,
                "recording_url": call.recording_path,
            },
            countdown=0,
        )
```

Также добавить поле `bitrix_call_id` в модель Call (опционально, как nullable String) — но это требует миграции. Для текущего подпроекта используем упрощённый подход: храним `bitrix_call_id` в `Call.asterisk_unique_id` с префиксом, или добавляем отдельное поле через миграцию.

**Добавить поле через миграцию:**

```bash
alembic revision -m "add bitrix_call_id to calls"
```

В новом файле миграции:
```python
def upgrade() -> None:
    op.add_column('calls', sa.Column('bitrix_call_id', sa.String(100), nullable=True))

def downgrade() -> None:
    op.drop_column('calls', 'bitrix_call_id')
```

Добавить поле в `app/models/call.py` после `asterisk_unique_id`:

```python
    bitrix_call_id: Mapped[str | None] = mapped_column(String(100))
```

- [ ] **Шаг 5.3: Запустить все тесты**

```bash
pytest tests/ -v --tb=short
```

Ожидаемый результат: ВСЕ тесты PASSED.

- [ ] **Шаг 5.4: Коммит**

```bash
git add app/routers/leads.py app/routers/webhooks.py app/models/call.py app/migrations/versions/
git commit -m "feat: auto-push leads to bitrix + sync call results after completion"
```

---

## Task 6: Итоговая проверка подпроекта 4

- [ ] **Шаг 6.1: Запустить все тесты**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pytest tests/ -v --tb=short
```

Ожидаемый результат: ВСЕ тесты PASSED.

- [ ] **Шаг 6.2: Проверить импорты и задачи**

```bash
python -c "
from app.clients.bitrix import BitrixClient, CALL_STATUS_ANSWERED
from app.services.bitrix_sync_service import BitrixSyncService
from app.tasks.sync_tasks import sync_call_to_bitrix, push_lead_to_bitrix
from app.routers.webhooks import handle_bitrix_event_async, bitrix_webhook
from app.worker import celery_app
tasks = [t for t in celery_app.tasks if t.startswith('app.')]
print('All imports OK')
print('Celery tasks:')
for t in sorted(tasks): print(f'  {t}')
assert 'app.tasks.sync_tasks.sync_call_to_bitrix' in tasks
assert 'app.tasks.sync_tasks.push_lead_to_bitrix' in tasks
print('PASS')
"
```

- [ ] **Шаг 6.3: Проверить git log**

```bash
git log --oneline -8
```

- [ ] **Шаг 6.4: Финальный коммит**

```bash
git add docs/
git commit -m "docs: add bitrix24 integration plan"
```

---

## Результат Подпроекта 4

После выполнения всех задач:

✅ `BitrixClient` — async HTTP к Bitrix24 REST API (register/finish call, CRUD leads)  
✅ `BitrixSyncService` — маппинг статусов, push lead, sync call  
✅ Celery tasks: `sync_call_to_bitrix`, `push_lead_to_bitrix`  
✅ `POST /webhooks/bitrix` — кнопка звонка → dial_lead, создание лида → local sync  
✅ Авто-пуш лида в Bitrix при создании через платформу  
✅ Call.bitrix_call_id для привязки Asterisk звонка к Bitrix  
✅ Тесты: 15+ новых (client, sync service, webhook)  

**Система готова к production:** менеджер нажимает "Позвонить" в Bitrix → Asterisk набирает клиента → результат синхронизируется обратно в CRM.
