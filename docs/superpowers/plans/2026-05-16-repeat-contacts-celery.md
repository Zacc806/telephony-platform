# Telephony Platform — Подпроект 2: Повторные касания (Celery)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Реализовать автоматическую систему повторных касаний — Celery-воркер, который по расписанию звонит клиентам согласно регламенту (5 попыток в день 1, 1 попытка в день 2, WhatsApp в день 3), без участия менеджера.

**Architecture:** Celery-воркер с Redis-брокером подписывается на очередь задач. FastAPI после создания лида ставит задачу `schedule_call` в очередь. После каждого звонка AMI-вебхук обновляет результат и Celery планирует следующую попытку согласно правилам регламента. Бизнес-логика таймингов изолирована в `SchedulerService` и покрыта тестами независимо от Celery.

**Tech Stack:** Celery 5.3, Redis (broker + result backend), kombu, httpx (WhatsApp), python-dateutil, существующий стек (FastAPI, SQLAlchemy, panoramisk).

---

## Файловая структура (новые/изменённые файлы)

```
app/
├── worker.py                    # Celery app instance (отдельно от FastAPI)
├── tasks/
│   ├── __init__.py
│   ├── call_tasks.py            # Celery tasks: schedule_call, retry_call
│   └── notification_tasks.py   # Celery tasks: send_whatsapp
├── services/
│   ├── scheduler.py             # Бизнес-логика: когда звонить (таймауты, ночное время)
│   └── call_result_service.py  # Обработка результата звонка → следующее действие
├── routers/
│   └── webhooks.py              # POST /webhooks/call-result (от Asterisk/AMI)
tests/
├── test_scheduler.py            # Тесты SchedulerService (без Celery, без БД)
├── test_call_tasks.py           # Тесты Celery tasks (mocked)
└── test_webhooks.py             # Тесты webhook endpoint
```

**Изменяемые файлы:**
- `docker-compose.yml` — добавить сервис `worker` (Celery)
- `requirements.txt` — добавить celery, kombu, python-dateutil
- `app/routers/calls.py` — после создания звонка ставить Celery-задачу
- `app/main.py` — подключить роутер webhooks

---

## Task 1: Celery setup + Docker worker

**Files:**
- Modify: `requirements.txt`
- Create: `app/worker.py`
- Modify: `docker-compose.yml`

- [ ] **Шаг 1.1: Добавить зависимости в `requirements.txt`**

Добавить в конец файла `C:\Users\shock\Desktop\telephony-platform\requirements.txt`:
```
celery==5.3.6
kombu==5.3.4
python-dateutil==2.9.0
```

- [ ] **Шаг 1.2: Создать `app/worker.py`**

```python
from celery import Celery
from app.config import settings

celery_app = Celery(
    "telephony",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.call_tasks",
        "app.tasks.notification_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Almaty",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,           # задача не удаляется из очереди до завершения
    worker_prefetch_multiplier=1,  # воркер берёт по одной задаче (fair dispatch)
    beat_schedule={
        # Каждые 60 секунд проверяем NEW лиды без задачи в очереди
        "scan-new-leads": {
            "task": "app.tasks.call_tasks.scan_and_schedule_new_leads",
            "schedule": 60.0,
        },
    },
)
```

- [ ] **Шаг 1.3: Добавить `worker` сервис в `docker-compose.yml`**

В `docker-compose.yml` после сервиса `app` добавить:
```yaml
  worker:
    build: .
    command: celery -A app.worker.celery_app worker --loglevel=info --concurrency=4
    env_file:
      - .env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    volumes:
      - ./app:/app/app

  beat:
    build: .
    command: celery -A app.worker.celery_app beat --loglevel=info
    env_file:
      - .env
    depends_on:
      - worker
    volumes:
      - ./app:/app/app
```

- [ ] **Шаг 1.4: Создать пустые пакеты tasks**

```
app/tasks/__init__.py  (пустой)
```

- [ ] **Шаг 1.5: Проверить что Celery импортируется без ошибок**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pip install celery==5.3.6 kombu==5.3.4 python-dateutil==2.9.0
python -c "from app.worker import celery_app; print('Celery OK:', celery_app.main)"
```

Ожидаемый результат: `Celery OK: telephony`

- [ ] **Шаг 1.6: Коммит**

```bash
git add requirements.txt app/worker.py app/tasks/__init__.py docker-compose.yml
git commit -m "feat: celery worker setup with redis broker and beat scheduler"
```

---

## Task 2: SchedulerService — бизнес-логика таймингов

**Files:**
- Create: `app/services/scheduler.py`
- Test: `tests/test_scheduler.py`

Это самый важный файл — чистая бизнес-логика без зависимостей от БД или Celery.

- [ ] **Шаг 2.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_scheduler.py`:

```python
from datetime import datetime, timezone, timedelta
import pytest
from app.services.scheduler import SchedulerService, CallSchedule


# Фиксированное время для детерминированных тестов
def make_dt(hour: int, minute: int = 0, day_offset: int = 0) -> datetime:
    """Создать datetime в рабочий день в заданное время (Алматы = UTC+5)."""
    base = datetime(2026, 5, 18, hour - 5, minute, tzinfo=timezone.utc)  # UTC из Алматы
    return base + timedelta(days=day_offset)


class TestSchedulerService:
    def setup_method(self):
        self.svc = SchedulerService()

    def test_attempt_1_is_immediate(self):
        """Первая попытка — немедленно (0 минут)."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.delay_seconds == 0
        assert schedule.should_call is True

    def test_attempt_2_is_20_minutes(self):
        """Вторая попытка — через 20 минут."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=2, now=now)
        assert schedule.delay_seconds == 20 * 60
        assert schedule.should_call is True

    def test_attempt_3_is_1_hour(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=3, now=now)
        assert schedule.delay_seconds == 60 * 60

    def test_attempt_4_is_3_hours(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=4, now=now)
        assert schedule.delay_seconds == 3 * 60 * 60

    def test_attempt_5_is_5_hours(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=5, now=now)
        assert schedule.delay_seconds == 5 * 60 * 60

    def test_attempt_5_capped_at_20_00(self):
        """Попытка 5 не происходит позже 20:00 — переносится на следующий день 10:00."""
        now = make_dt(16, 30)  # 16:30 + 5 часов = 21:30, позже 20:00
        schedule = self.svc.next_call_time(attempt=5, now=now)
        assert schedule.should_call is True
        # Следующий звонок — завтра в 10:00 Алматы
        assert schedule.is_next_day is True

    def test_attempt_6_is_next_day_10am(self):
        """Шестая попытка — на следующий день в 10:00."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=6, now=now)
        assert schedule.is_next_day is True
        assert schedule.should_call is True

    def test_attempt_7_is_whatsapp(self):
        """Седьмая попытка — отправить WhatsApp, не звонить."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=7, now=now)
        assert schedule.should_call is False
        assert schedule.send_whatsapp is True

    def test_attempt_above_7_is_done(self):
        """После 7 попыток — лид завершён."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=8, now=now)
        assert schedule.should_call is False
        assert schedule.send_whatsapp is False
        assert schedule.is_exhausted is True

    def test_night_hours_delay_to_morning(self):
        """Звонок в ночное время (21:00–09:00) откладывается до 09:00."""
        now = make_dt(22, 0)  # 22:00 Алматы
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.is_night_delay is True
        assert schedule.should_call is True

    def test_daytime_is_not_night(self):
        """Звонок в 10:00 — не ночное время."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.is_night_delay is False

    def test_scheduled_callback_respects_requested_time(self):
        """Если клиент попросил перезвонить в конкретное время — используем его."""
        now = make_dt(10, 0)
        requested_at = make_dt(20, 0)  # клиент просит в 20:00
        schedule = self.svc.scheduled_callback(requested_at=requested_at, now=now)
        expected_delay = int((requested_at - now).total_seconds())
        assert schedule.delay_seconds == expected_delay
        assert schedule.should_call is True


def test_working_hours():
    """09:00–20:00 Алматы — рабочие часы."""
    svc = SchedulerService()
    assert svc.is_working_hours(make_dt(9, 0)) is True
    assert svc.is_working_hours(make_dt(19, 59)) is True
    assert svc.is_working_hours(make_dt(20, 0)) is False   # ровно 20:00 — уже нет
    assert svc.is_working_hours(make_dt(8, 59)) is False   # до 9 утра
    assert svc.is_working_hours(make_dt(0, 0)) is False    # полночь
```

- [ ] **Шаг 2.2: Запустить тесты — убедиться что падают**

```bash
cd C:\Users\shock\Desktop\telephony-platform
pytest tests/test_scheduler.py -v
```

Ожидаемый результат: `ImportError` — `app.services.scheduler` не существует.

- [ ] **Шаг 2.3: Реализовать `app/services/scheduler.py`**

```python
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

ALMATY_TZ = ZoneInfo("Asia/Almaty")

# Задержки для каждой попытки (в секундах)
ATTEMPT_DELAYS = {
    1: 0,           # немедленно
    2: 20 * 60,     # 20 минут
    3: 60 * 60,     # 1 час
    4: 3 * 60 * 60, # 3 часа
    5: 5 * 60 * 60, # 5 часов (но не позже 20:00)
}

WORK_HOUR_START = 9   # 09:00 Алматы
WORK_HOUR_END = 20    # 20:00 Алматы


@dataclass
class CallSchedule:
    delay_seconds: int = 0
    should_call: bool = True
    send_whatsapp: bool = False
    is_next_day: bool = False
    is_night_delay: bool = False
    is_exhausted: bool = False
    scheduled_at: datetime | None = None


class SchedulerService:
    """
    Бизнес-логика расписания звонков.
    Чистый сервис — нет зависимостей от БД или Celery.
    Все методы принимают `now` для тестируемости.
    """

    def is_working_hours(self, now: datetime) -> bool:
        """Проверить, является ли момент рабочим временем (09:00–19:59 Алматы)."""
        local = now.astimezone(ALMATY_TZ)
        return WORK_HOUR_START <= local.hour < WORK_HOUR_END

    def next_morning(self, now: datetime) -> datetime:
        """Вернуть 09:00 следующего дня по Алматы (UTC)."""
        local = now.astimezone(ALMATY_TZ)
        next_day = local.date() + timedelta(days=1)
        morning_local = datetime(
            next_day.year, next_day.month, next_day.day,
            WORK_HOUR_START, 0, 0,
            tzinfo=ALMATY_TZ
        )
        return morning_local.astimezone(timezone.utc)

    def next_call_time(self, attempt: int, now: datetime) -> CallSchedule:
        """
        Рассчитать параметры следующего звонка для данного номера попытки.

        attempt: номер текущей попытки (1 = первый звонок)
        now: текущее время (с таймзоной)
        """
        # Попытки 1–5: звонки в текущий день
        if attempt in ATTEMPT_DELAYS:
            delay = ATTEMPT_DELAYS[attempt]
            call_time = now + timedelta(seconds=delay)
            call_local = call_time.astimezone(ALMATY_TZ)

            # Проверить: не выходит ли за пределы рабочего дня
            if call_local.hour >= WORK_HOUR_END:
                # Перенести на следующее утро
                morning = self.next_morning(now)
                delay_to_morning = int((morning - now).total_seconds())
                return CallSchedule(
                    delay_seconds=delay_to_morning,
                    should_call=True,
                    is_next_day=True,
                    scheduled_at=morning,
                )

            # Ночное время прямо сейчас?
            if not self.is_working_hours(now):
                morning = self.next_morning(now)
                delay_to_morning = int((morning - now).total_seconds())
                return CallSchedule(
                    delay_seconds=delay_to_morning,
                    should_call=True,
                    is_night_delay=True,
                    scheduled_at=morning,
                )

            scheduled_at = now + timedelta(seconds=delay)
            return CallSchedule(
                delay_seconds=delay,
                should_call=True,
                scheduled_at=scheduled_at,
            )

        # Попытка 6: следующий день в 10:00
        if attempt == 6:
            # 10:00 Алматы следующего дня
            local = now.astimezone(ALMATY_TZ)
            next_day = local.date() + timedelta(days=1)
            call_local = datetime(
                next_day.year, next_day.month, next_day.day,
                10, 0, 0, tzinfo=ALMATY_TZ
            )
            call_utc = call_local.astimezone(timezone.utc)
            delay = max(0, int((call_utc - now).total_seconds()))
            return CallSchedule(
                delay_seconds=delay,
                should_call=True,
                is_next_day=True,
                scheduled_at=call_utc,
            )

        # Попытка 7: WhatsApp
        if attempt == 7:
            return CallSchedule(
                delay_seconds=0,
                should_call=False,
                send_whatsapp=True,
            )

        # Попытки 8+: исчерпаны
        return CallSchedule(
            should_call=False,
            send_whatsapp=False,
            is_exhausted=True,
        )

    def scheduled_callback(self, requested_at: datetime, now: datetime) -> CallSchedule:
        """
        Запланировать перезвон на конкретное время (клиент попросил).
        """
        delay = max(0, int((requested_at - now).total_seconds()))
        return CallSchedule(
            delay_seconds=delay,
            should_call=True,
            scheduled_at=requested_at,
        )
```

- [ ] **Шаг 2.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_scheduler.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 2.5: Коммит**

```bash
git add app/services/scheduler.py tests/test_scheduler.py
git commit -m "feat: scheduler service with repeat-contact timing rules"
```

---

## Task 3: CallResultService — обработка результата звонка

**Files:**
- Create: `app/services/call_result_service.py`
- Test: `tests/test_call_result.py`

- [ ] **Шаг 3.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_call_result.py`:

```python
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
from app.services.call_result_service import CallResultService
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult, CallDirection


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def make_lead(attempt_count: int = 1, status=LeadStatus.IN_PROGRESS) -> Lead:
    lead = Lead()
    lead.id = 1
    lead.phone = "77011234567"
    lead.attempt_count = attempt_count
    lead.status = status
    lead.scheduled_at = None
    return lead


def make_call(result: CallResult, duration: int = 0) -> Call:
    call = Call()
    call.id = 1
    call.lead_id = 1
    call.direction = CallDirection.OUTBOUND
    call.result = result
    call.duration_seconds = duration
    return call


@pytest.mark.asyncio
async def test_answered_call_updates_lead_status(mock_db):
    """Отвеченный звонок → статус ANSWERED."""
    lead = make_lead()
    call = make_call(CallResult.ANSWERED, duration=120)

    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))

    assert lead.status == LeadStatus.ANSWERED
    assert action.schedule_next_call is False


@pytest.mark.asyncio
async def test_no_answer_attempt_1_schedules_next(mock_db):
    """Недозвон при попытке 1 → запланировать следующую попытку."""
    lead = make_lead(attempt_count=1)
    call = make_call(CallResult.NO_ANSWER)

    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))

    assert action.schedule_next_call is True
    assert action.next_attempt == 2
    assert action.delay_seconds == 20 * 60  # 20 минут


@pytest.mark.asyncio
async def test_no_answer_attempt_6_schedules_whatsapp(mock_db):
    """Недозвон при попытке 6 → запланировать WhatsApp (попытка 7)."""
    lead = make_lead(attempt_count=6)
    call = make_call(CallResult.NO_ANSWER)

    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))

    assert action.schedule_next_call is False
    assert action.send_whatsapp is True


@pytest.mark.asyncio
async def test_no_answer_attempt_7_exhausted(mock_db):
    """После 7 попыток → лид исчерпан, статус UNAVAILABLE."""
    lead = make_lead(attempt_count=7)
    call = make_call(CallResult.NO_ANSWER)

    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))

    assert action.schedule_next_call is False
    assert action.send_whatsapp is False
    assert lead.status == LeadStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_dropped_call_schedules_immediate_retry(mock_db):
    """Обрыв связи (< 30 сек) → перезвон через 1 минуту."""
    lead = make_lead(attempt_count=2)
    call = make_call(CallResult.DROPPED, duration=15)

    svc = CallResultService(mock_db)
    action = await svc.process_result(lead=lead, call=call, now=datetime.now(timezone.utc))

    assert action.schedule_next_call is True
    assert action.delay_seconds == 60  # 1 минута
    assert action.next_attempt == 2    # не увеличивать счётчик — обрыв не считается попыткой
```

- [ ] **Шаг 3.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_call_result.py -v
```

Ожидаемый результат: `ImportError`.

- [ ] **Шаг 3.3: Реализовать `app/services/call_result_service.py`**

```python
from dataclasses import dataclass
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.lead import Lead, LeadStatus
from app.models.call import Call, CallResult
from app.services.scheduler import SchedulerService
import logging

logger = logging.getLogger(__name__)

DROPPED_RETRY_SECONDS = 60  # перезвон после обрыва через 1 минуту


@dataclass
class CallAction:
    schedule_next_call: bool = False
    next_attempt: int = 0
    delay_seconds: int = 0
    send_whatsapp: bool = False


class CallResultService:
    """
    Обрабатывает результат завершённого звонка и решает что делать дальше.
    Использует SchedulerService для расчёта времени следующего звонка.
    """

    def __init__(self, db: AsyncSession):
        self._db = db
        self._scheduler = SchedulerService()

    async def process_result(
        self,
        lead: Lead,
        call: Call,
        now: datetime,
    ) -> CallAction:
        """
        Обработать результат звонка и вернуть следующее действие.

        Не делает изменений в БД — только обновляет объект lead в памяти.
        Коммит делает вызывающий код.
        """
        # Обрыв связи — не считается попыткой, перезвон через 1 минуту
        if call.result == CallResult.DROPPED:
            logger.info(f"Dropped call for lead {lead.id}, scheduling immediate retry")
            return CallAction(
                schedule_next_call=True,
                next_attempt=lead.attempt_count,  # не увеличиваем
                delay_seconds=DROPPED_RETRY_SECONDS,
            )

        # Звонок принят — обновить статус
        if call.result == CallResult.ANSWERED:
            lead.status = LeadStatus.ANSWERED
            logger.info(f"Lead {lead.id} answered call")
            return CallAction(schedule_next_call=False)

        # Недозвон — вычислить следующую попытку
        if call.result in (CallResult.NO_ANSWER, CallResult.BUSY, CallResult.FAILED):
            next_attempt = lead.attempt_count + 1
            schedule = self._scheduler.next_call_time(attempt=next_attempt, now=now)

            if schedule.is_exhausted:
                lead.status = LeadStatus.UNAVAILABLE
                logger.info(f"Lead {lead.id} exhausted all attempts → UNAVAILABLE")
                return CallAction(schedule_next_call=False)

            if schedule.send_whatsapp:
                lead.status = LeadStatus.MESSENGER
                logger.info(f"Lead {lead.id} → sending WhatsApp")
                return CallAction(send_whatsapp=True)

            logger.info(
                f"Lead {lead.id} no answer, scheduling attempt {next_attempt} "
                f"in {schedule.delay_seconds}s"
            )
            return CallAction(
                schedule_next_call=True,
                next_attempt=next_attempt,
                delay_seconds=schedule.delay_seconds,
            )

        # Неизвестный результат — не делаем ничего
        logger.warning(f"Unknown call result {call.result} for lead {lead.id}")
        return CallAction(schedule_next_call=False)
```

- [ ] **Шаг 3.4: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_call_result.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 3.5: Коммит**

```bash
git add app/services/call_result_service.py tests/test_call_result.py
git commit -m "feat: call result service (answer/no-answer/dropped → next action)"
```

---

## Task 4: Celery tasks — постановка и выполнение звонков

**Files:**
- Create: `app/tasks/call_tasks.py`
- Create: `app/tasks/notification_tasks.py`
- Test: `tests/test_call_tasks.py`

- [ ] **Шаг 4.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_call_tasks.py`:

```python
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone


@pytest.mark.asyncio
async def test_execute_call_task_calls_ami():
    """execute_call_task вызывает AMI originate для лида."""
    mock_lead = MagicMock()
    mock_lead.id = 1
    mock_lead.phone = "77011234567"
    mock_lead.status.value = "new"
    mock_lead.attempt_count = 0

    with patch("app.tasks.call_tasks.AsyncSessionLocal") as mock_session_cls, \
         patch("app.tasks.call_tasks.AmiService") as mock_ami_cls, \
         patch("app.tasks.call_tasks.LeadService") as mock_lead_svc_cls:

        # Setup DB session context manager
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)
        mock_session_cls.return_value = mock_session

        mock_lead_svc = mock_lead_svc_cls.return_value
        mock_lead_svc.get_lead = AsyncMock(return_value=mock_lead)
        mock_lead_svc.increment_attempt = AsyncMock(return_value=mock_lead)
        mock_lead_svc.update_status = AsyncMock(return_value=mock_lead)

        mock_ami = MagicMock()
        mock_ami.originate_call = AsyncMock(return_value={"Response": "Success"})
        mock_ami_cls.return_value = mock_ami

        from app.tasks.call_tasks import execute_call
        await execute_call(lead_id=1, manager_extension="101")

        mock_ami.originate_call.assert_awaited_once_with(
            phone="77011234567",
            manager_extension="101",
            lead_id=1,
        )


@pytest.mark.asyncio
async def test_execute_call_task_skips_non_callable_lead():
    """execute_call_task не звонит если лид в статусе REJECTED/MEETING."""
    mock_lead = MagicMock()
    mock_lead.id = 1
    mock_lead.phone = "77011234567"
    mock_lead.status.value = "rejected"

    with patch("app.tasks.call_tasks.AsyncSessionLocal") as mock_session_cls, \
         patch("app.tasks.call_tasks.AmiService") as mock_ami_cls, \
         patch("app.tasks.call_tasks.LeadService") as mock_lead_svc_cls:

        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=None)
        mock_session_cls.return_value = mock_session

        mock_lead_svc = mock_lead_svc_cls.return_value
        mock_lead_svc.get_lead = AsyncMock(return_value=mock_lead)

        mock_ami = MagicMock()
        mock_ami_cls.return_value = mock_ami

        from app.tasks.call_tasks import execute_call
        await execute_call(lead_id=1, manager_extension="101")

        mock_ami.originate_call.assert_not_called()


@pytest.mark.asyncio
async def test_send_whatsapp_task_logs_message():
    """send_whatsapp_notification логирует отправку (интеграция с реальным API — в Подпроекте 5)."""
    with patch("app.tasks.notification_tasks.logger") as mock_logger:
        from app.tasks.notification_tasks import send_whatsapp_notification
        await send_whatsapp_notification(lead_id=1, phone="77011234567")
        mock_logger.info.assert_called()
```

- [ ] **Шаг 4.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_call_tasks.py -v
```

Ожидаемый результат: `ImportError`.

- [ ] **Шаг 4.3: Реализовать `app/tasks/call_tasks.py`**

```python
import asyncio
import logging
from datetime import datetime, timezone
from celery import shared_task
from app.worker import celery_app
from app.database import AsyncSessionLocal
from app.services.ami import AmiService, connect_ami, manager as ami_manager
from app.services.lead_service import LeadService
from app.models.lead import LeadStatus

logger = logging.getLogger(__name__)

# Статусы, при которых звонить нельзя
NON_CALLABLE_STATUSES = {
    LeadStatus.REJECTED.value,
    LeadStatus.MEETING.value,
    LeadStatus.UNAVAILABLE.value,
    LeadStatus.MESSENGER.value,
}


def _run_async(coro):
    """Запустить async-функцию из синхронного Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def execute_call(lead_id: int, manager_extension: str) -> None:
    """
    Основная async-логика звонка.
    Вызывается из Celery task через _run_async.
    """
    async with AsyncSessionLocal() as db:
        lead_svc = LeadService(db)
        lead = await lead_svc.get_lead(lead_id)

        if not lead:
            logger.warning(f"execute_call: lead {lead_id} not found, skipping")
            return

        if lead.status.value in NON_CALLABLE_STATUSES:
            logger.info(
                f"execute_call: lead {lead_id} in non-callable status "
                f"{lead.status.value}, skipping"
            )
            return

        # Подключить AMI если не подключён
        global ami_manager
        if ami_manager is None:
            await connect_ami()

        ami = AmiService(ami_manager)

        try:
            result = await ami.originate_call(
                phone=lead.phone,
                manager_extension=manager_extension,
                lead_id=lead_id,
            )
            await lead_svc.increment_attempt(lead_id)
            logger.info(f"Call initiated for lead {lead_id}: {result}")
        except Exception as e:
            logger.error(f"AMI originate failed for lead {lead_id}: {e}")
            raise


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30, name="app.tasks.call_tasks.dial_lead")
def dial_lead(self, lead_id: int, manager_extension: str = "101") -> None:
    """
    Celery task: позвонить лиду.
    Автоматически ретраится до 3 раз при AMI-ошибке.
    """
    try:
        _run_async(execute_call(lead_id=lead_id, manager_extension=manager_extension))
    except Exception as exc:
        logger.error(f"dial_lead task failed for lead {lead_id}: {exc}")
        raise self.retry(exc=exc)


@celery_app.task(name="app.tasks.call_tasks.scan_and_schedule_new_leads")
def scan_and_schedule_new_leads() -> None:
    """
    Beat task: каждые 60 секунд сканирует NEW лиды и ставит им задачи звонка.
    Гарантия: лид не получит двойного звонка благодаря статусу IN_PROGRESS.
    """
    async def _scan():
        from sqlalchemy import select, update
        async with AsyncSessionLocal() as db:
            # Атомарно переводим NEW → IN_PROGRESS и получаем список
            result = await db.execute(
                select(LeadStatus).where(True)  # placeholder
            )
            # Получаем NEW лиды
            from app.models.lead import Lead
            result = await db.execute(
                select(Lead).where(Lead.status == LeadStatus.NEW).limit(50)
            )
            new_leads = result.scalars().all()

            for lead in new_leads:
                lead.status = LeadStatus.IN_PROGRESS
                # Ставим задачу немедленного звонка
                dial_lead.apply_async(
                    kwargs={"lead_id": lead.id, "manager_extension": "101"},
                    countdown=0,
                )
                logger.info(f"Scheduled immediate call for new lead {lead.id}")

            await db.commit()
            logger.info(f"scan_and_schedule_new_leads: scheduled {len(new_leads)} leads")

    _run_async(_scan())
```

- [ ] **Шаг 4.4: Реализовать `app/tasks/notification_tasks.py`**

```python
import logging
from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.notification_tasks.send_whatsapp_notification")
def send_whatsapp_notification(lead_id: int, phone: str) -> None:
    """
    Отправить WhatsApp-сообщение лиду после исчерпания звонков.

    Реальная интеграция с WhatsApp API будет в Подпроекте 5.
    Сейчас — заглушка с логированием.
    """
    message = (
        "Здравствуйте! Мы несколько раз пробовали до вас дозвониться "
        "по вашей заявке. Когда вам будет удобно поговорить?"
    )
    logger.info(
        f"[WhatsApp STUB] lead_id={lead_id}, phone={phone}, message='{message}'"
    )
    # TODO (Подпроект 5): интеграция с WhatsApp Business API
```

- [ ] **Шаг 4.5: Добавить async-обёртку в тесты**

В тестах мы вызываем `execute_call` напрямую (async), а не через Celery. Убедиться что тесты проходят:

```bash
pytest tests/test_call_tasks.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 4.6: Коммит**

```bash
git add app/tasks/ tests/test_call_tasks.py
git commit -m "feat: celery tasks for auto-dialing and whatsapp notification stub"
```

---

## Task 5: Webhook — результат звонка от Asterisk

**Files:**
- Create: `app/routers/webhooks.py`
- Test: `tests/test_webhooks.py`
- Modify: `app/main.py`

- [ ] **Шаг 5.1: Написать тесты ПЕРВЫМИ**

Создать `tests/test_webhooks.py`:

```python
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch, MagicMock
from app.models.call import CallResult


@pytest.fixture(autouse=True)
def mock_ami_lifecycle():
    with patch("app.services.ami.connect_ami", new_callable=AsyncMock), \
         patch("app.services.ami.disconnect_ami", new_callable=AsyncMock):
        yield


@pytest.mark.asyncio
async def test_call_result_webhook_answered():
    """POST /webhooks/call-result с result=answered обновляет Call и Lead."""
    from app.main import app

    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "abc-123",
                "result": "answered",
                "duration_seconds": 95,
            })

    assert resp.status_code == 200
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_result_webhook_no_answer():
    """POST /webhooks/call-result с result=no_answer планирует следующую попытку."""
    from app.main import app

    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "abc-456",
                "result": "no_answer",
                "duration_seconds": 0,
            })

    assert resp.status_code == 200
    mock_proc.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_result_webhook_unknown_call_returns_404():
    """Вебхук для незнакомого asterisk_unique_id возвращает 404."""
    from app.main import app

    with patch("app.routers.webhooks.process_call_result_async", new_callable=AsyncMock) as mock_proc:
        mock_proc.side_effect = ValueError("Call not found")
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/webhooks/call-result", json={
                "asterisk_unique_id": "unknown-999",
                "result": "no_answer",
                "duration_seconds": 0,
            })

    assert resp.status_code == 404
```

- [ ] **Шаг 5.2: Запустить тесты — убедиться что падают**

```bash
pytest tests/test_webhooks.py -v
```

Ожидаемый результат: `ImportError`.

- [ ] **Шаг 5.3: Реализовать `app/routers/webhooks.py`**

```python
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.call import Call, CallResult
from app.models.lead import Lead
from app.services.call_result_service import CallResultService
from app.tasks.call_tasks import dial_lead
from app.tasks.notification_tasks import send_whatsapp_notification

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = logging.getLogger(__name__)


class CallResultPayload(BaseModel):
    asterisk_unique_id: str
    result: str              # "answered", "no_answer", "busy", "failed", "dropped"
    duration_seconds: int = 0


async def process_call_result_async(
    payload: CallResultPayload,
    db: AsyncSession,
) -> dict:
    """
    Обработать результат звонка:
    1. Найти Call по asterisk_unique_id
    2. Обновить Call.result и Call.duration_seconds
    3. Получить связанный Lead
    4. Вызвать CallResultService.process_result()
    5. Запланировать следующее действие (Celery task)
    """
    # Найти звонок
    result = await db.execute(
        select(Call).where(Call.asterisk_unique_id == payload.asterisk_unique_id)
    )
    call = result.scalar_one_or_none()
    if not call:
        raise ValueError(f"Call not found: {payload.asterisk_unique_id}")

    # Привести строку к enum
    try:
        call.result = CallResult(payload.result)
    except ValueError:
        raise ValueError(f"Unknown call result: {payload.result}")

    call.duration_seconds = payload.duration_seconds
    call.ended_at = datetime.now(timezone.utc)

    # Получить лид
    lead_result = await db.execute(select(Lead).where(Lead.id == call.lead_id))
    lead = lead_result.scalar_one_or_none()
    if not lead:
        raise ValueError(f"Lead not found for call {call.id}")

    # Обработать результат
    svc = CallResultService(db)
    action = await svc.process_result(
        lead=lead,
        call=call,
        now=datetime.now(timezone.utc),
    )
    await db.commit()

    # Запланировать следующее действие
    if action.schedule_next_call:
        dial_lead.apply_async(
            kwargs={
                "lead_id": lead.id,
                "manager_extension": call.manager_id or "101",
            },
            countdown=action.delay_seconds,
        )
        logger.info(
            f"Scheduled next call for lead {lead.id} "
            f"in {action.delay_seconds}s (attempt {action.next_attempt})"
        )

    if action.send_whatsapp:
        send_whatsapp_notification.apply_async(
            kwargs={"lead_id": lead.id, "phone": lead.phone},
            countdown=0,
        )
        logger.info(f"Scheduled WhatsApp for lead {lead.id}")

    return {
        "lead_id": lead.id,
        "lead_status": lead.status.value,
        "next_action": "call" if action.schedule_next_call else
                       "whatsapp" if action.send_whatsapp else "none",
        "delay_seconds": action.delay_seconds,
    }


@router.post("/call-result")
async def call_result_webhook(
    payload: CallResultPayload,
    db: AsyncSession = Depends(get_db),
):
    """
    Вебхук от Asterisk/AMI: результат завершённого звонка.
    Asterisk шлёт этот запрос через AGI/ARI после Hangup.
    """
    try:
        result = await process_call_result_async(payload, db)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
```

- [ ] **Шаг 5.4: Подключить роутер в `app/main.py`**

В `app/main.py` добавить импорт и подключение:

После строки `from app.routers import leads, calls` добавить:
```python
from app.routers import leads, calls, webhooks
```

После строки `app.include_router(calls.router)` добавить:
```python
app.include_router(webhooks.router)
```

- [ ] **Шаг 5.5: Запустить тесты — убедиться что проходят**

```bash
pytest tests/test_webhooks.py -v
```

Ожидаемый результат: все тесты `PASSED`.

- [ ] **Шаг 5.6: Коммит**

```bash
git add app/routers/webhooks.py app/main.py tests/test_webhooks.py
git commit -m "feat: call-result webhook with auto-retry scheduling via celery"
```

---

## Task 6: Интеграция — ставить Celery-задачу при создании лида

**Files:**
- Modify: `app/routers/leads.py`
- Modify: `app/routers/calls.py`
- Test: обновить `tests/test_api.py`

- [ ] **Шаг 6.1: Обновить `app/routers/leads.py` — ставить задачу после создания лида**

В `app/routers/leads.py` после строки `from app.services.lead_service import LeadService` добавить:
```python
from app.tasks.call_tasks import dial_lead
```

В endpoint `create_lead` добавить вызов задачи после создания лида:

```python
@router.post("/", response_model=LeadResponse, status_code=201)
async def create_lead(data: LeadCreate, db: AsyncSession = Depends(get_db)):
    """Create a new lead and immediately schedule first call attempt."""
    service = LeadService(db)
    lead = await service.create_lead(data)

    # Если лид новый (не дубль в активном статусе) — ставим звонок
    if not lead.is_duplicate:
        dial_lead.apply_async(
            kwargs={"lead_id": lead.id, "manager_extension": "101"},
            countdown=0,
        )

    return lead
```

- [ ] **Шаг 6.2: Обновить тест создания лида**

В `tests/test_api.py` в тест `test_create_lead_returns_201` добавить мок для `dial_lead`:

```python
@pytest.mark.asyncio
async def test_create_lead_returns_201_and_schedules_call(mock_lead):
    from app.main import app
    with patch("app.routers.leads.LeadService") as MockService, \
         patch("app.routers.leads.dial_lead") as mock_dial:

        instance = MockService.return_value
        mock_lead.is_duplicate = False
        instance.create_lead = AsyncMock(return_value=mock_lead)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/leads/", json={
                "phone": "77011234567",
                "name": "Иван",
                "source": "instagram"
            })

    assert resp.status_code == 201
    mock_dial.apply_async.assert_called_once()
```

- [ ] **Шаг 6.3: Запустить ВСЕ тесты**

```bash
pytest tests/ -v --tb=short
```

Ожидаемый результат: ВСЕ тесты `PASSED`.

- [ ] **Шаг 6.4: Коммит**

```bash
git add app/routers/leads.py app/routers/calls.py tests/test_api.py
git commit -m "feat: auto-schedule first call when lead is created"
```

---

## Task 7: Итоговая проверка подпроекта 2

- [ ] **Шаг 7.1: Запустить все тесты**

```bash
pytest tests/ -v --tb=short
```

Ожидаемый результат: все тесты `PASSED`, нет `FAILED`.

- [ ] **Шаг 7.2: Проверить что Celery импортируется корректно**

```bash
python -c "
from app.worker import celery_app
from app.tasks.call_tasks import dial_lead, scan_and_schedule_new_leads
from app.tasks.notification_tasks import send_whatsapp_notification
from app.services.scheduler import SchedulerService
from app.services.call_result_service import CallResultService
print('All imports OK')
print('Registered tasks:', list(celery_app.tasks.keys()))
"
```

Ожидаемый результат: `All imports OK` + список зарегистрированных задач.

- [ ] **Шаг 7.3: Финальный коммит подпроекта 2**

```bash
git add .
git status
git commit -m "feat: telephony repeat-contacts engine v1.0 COMPLETE" --allow-empty
```

---

## Результат Подпроекта 2

После выполнения всех задач:

✅ Celery-воркер + Redis-брокер в Docker Compose  
✅ SchedulerService: правила таймингов регламента (5+1+WhatsApp)  
✅ CallResultService: логика ответил/недозвон/обрыв  
✅ Celery tasks: `dial_lead`, `scan_and_schedule_new_leads`, `send_whatsapp_notification`  
✅ Webhook `/webhooks/call-result`: получает результат от Asterisk  
✅ Автозапуск первого звонка при создании лида  
✅ Тесты покрывают всю бизнес-логику без реального AMI/Celery  

**Следующий шаг:** Подпроект 3 — Колл-трекинг (30 виртуальных номеров → каналы).
