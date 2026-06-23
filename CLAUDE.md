# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Unified telephony platform replacing three legacy phone systems (Zvandau, Bitrix, Freedom) for a real-estate sales operation. It auto-dials new leads within ~30 seconds, runs an automated repeat-contact regimen, does call tracking (virtual number → acquisition channel), syncs with Bitrix24 CRM, and sends WhatsApp/Telegram messages. The business domain and most code comments are in Russian; `PR_DESCRIPTION.md` is the fullest narrative spec.

## Commands

```bash
# Tests — no DB/Redis/Asterisk needed (all external I/O is mocked, see below)
pytest                              # full suite
pytest tests/test_scheduler.py     # single file
pytest tests/test_scheduler.py::test_name -v   # single test
pytest -k "tracking"               # by keyword

# Run the stack (postgres, redis, asterisk, app, worker, beat)
docker compose up -d
docker compose up postgres redis -d        # just infra for local dev
docker compose run --rm app alembic upgrade head      # apply migrations
docker compose run --rm app python scripts/seed_tracking_numbers.py

# Migrations (autogenerate from model changes)
alembic revision --autogenerate -m "description"
alembic upgrade head

# Run API locally (needs DATABASE_URL/REDIS_URL pointing at localhost)
uvicorn app.main:app --reload
celery -A app.worker.celery_app worker --loglevel=info --concurrency=4
celery -A app.worker.celery_app beat --loglevel=info
```

`.env` is required (copy from `.env.example`). All external-credential settings (Bitrix, WhatsApp, Telegram, webhook secret) default to empty strings and the corresponding clients **gracefully no-op** when unset, so partial configs run fine.

## Architecture

Three runtime processes share one codebase (`docker-compose.yml`): **app** (FastAPI), **worker** (Celery), **beat** (Celery scheduler). They communicate only through PostgreSQL (state) and Redis (Celery broker/backend). Asterisk is driven over AMI and calls back into the app via webhooks.

```
inbound/outbound call → Asterisk → POST /webhooks/{call-result,inbound-call}
new lead (API / Bitrix / inbound) → leads table (status=NEW)
beat (every 60s): scan NEW + overdue SCHEDULED leads → enqueue dial_lead
worker: dial_lead → AMI Originate; result webhook → CallResultService → next dial_lead
```

### The lead lifecycle is the core state machine

A `Lead.status` (`app/models/lead.py`, `LeadStatus` enum) drives everything:
`NEW → IN_PROGRESS → SCHEDULED/ANSWERED/MEETING/REJECTED/UNAVAILABLE/MESSENGER`.

- **Scanning vs. claiming:** `scan_and_schedule_new_leads` (beat, every 60s) uses `SELECT ... FOR UPDATE SKIP LOCKED` and flips `NEW → IN_PROGRESS` in the same transaction to avoid double-dialing across workers. It also picks up overdue `SCHEDULED` leads as a fallback. Inbound calls and Bitrix call-buttons enqueue `dial_lead` *immediately* rather than waiting for the beat tick.
- **Result → next action:** `CallResultService.process_result` (`app/services/call_result_service.py`) maps a completed call's `CallResult` to a `CallAction`. ANSWERED ends the chain; DROPPED retries in 60s *without* counting as an attempt; NO_ANSWER/BUSY/FAILED advance the attempt counter.
- **Timing logic lives in `SchedulerService`** (`app/services/scheduler.py`) and is deliberately **pure** — no DB or Celery, every method takes `now` for deterministic tests. Regimen: attempts 1–5 at 0/20m/1h/3h/5h, attempt 6 next day 10:00, attempt 7 → WhatsApp, then exhausted (UNAVAILABLE). Working hours are 09:00–20:00 **Asia/Almaty**; calls outside hours or past 20:00 defer to next morning 09:00. Celery itself is configured with `timezone="Asia/Almaty"`.

### Layering convention

`routers/` (HTTP) → `services/` (business logic) → `models/` (SQLAlchemy). Services take an `AsyncSession` in their constructor and **mutate ORM objects in memory; the caller commits.** External messaging integrations live in `clients/` (Bitrix, WhatsApp, Telegram) and are reached only through `tasks/` (Celery) — request handlers enqueue them with `.apply_async(...)`. The one exception is AMI: `/calls/dial` and `/calls/queue-status` call `AmiService` synchronously inside the request (via the `get_ami_service` dependency), and `/calls/dial` deletes its orphaned `Call` row if the AMI originate raises.

### Async-in-Celery bridge

Celery tasks are sync functions but the service/AMI/client layers are all `async`. Tasks wrap async coroutines with `run_async()` (`app/utils/async_utils.py`). Because workers are separate processes, every task opens its own `AsyncSessionLocal()` and lazily reconnects AMI (`app/services/ami.py` keeps a module-global `manager` singleton).

### AMI service

`AmiService.originate_call` rings the manager extension first, then bridges to the client (`Context: autodialer`, passes `LEAD_ID` and a `CALL_TOKEN`). Asterisk dialplan/config is in `asterisk/*.conf` (extensions, sip, manager, queues). The AMI port 5038 is intentionally **not** exposed outside the Docker network.

**Result feedback loop (correlation):** outbound originates have no Asterisk `UNIQUEID` known to the app, so each one is keyed by a `CALL_TOKEN` (a uuid). `execute_call` / `/calls/dial` create the `Call` row with `asterisk_unique_id=token`, hand the token to the dialplan as the `CALL_TOKEN` channel variable, and the `[autodialer]` context echoes it back to `/webhooks/call-result` (mapping `${DIALSTATUS}` → `CallResult`). Inbound is self-correlating: `[from-trunk]` POSTs `/webhooks/inbound-call` with the Asterisk `${UNIQUEID}` (which becomes the `Call.asterisk_unique_id`), then reports the queue outcome to `/webhooks/call-result`. Both POSTs use the `func_curl` `CURL()` function with the `X-Webhook-Secret` header from `${ENV(WEBHOOK_SECRET)}` (passed into the asterisk container in `docker-compose.yml`).

### Webhook security

`/webhooks/call-result` and `/webhooks/inbound-call` require the `X-Webhook-Secret` header matching `WEBHOOK_SECRET` (via the `verify_webhook_secret` dependency) — but the check is **skipped when `WEBHOOK_SECRET` is empty** (dev mode). `/webhooks/bitrix` always returns 200 to stop Bitrix retry storms.

## Testing notes

Tests mock all external I/O — there is no test DB, Redis, or Asterisk. The pattern: `patch(...)` the `LeadService`/`dial_lead`/client symbols *as imported into the router/task module* (e.g. `app.routers.leads.dial_lead`, not `app.tasks.call_tasks.dial_lead`), and assert on `.apply_async` calls. FastAPI endpoints are exercised via `httpx.AsyncClient` + `ASGITransport`. `pytest.ini` sets `asyncio_mode = auto` so `async def test_*` needs no decorator. `SchedulerService` tests pass explicit `now` values — keep that purity when changing scheduling logic.

## Known gotchas

- `manager_extension` is hardcoded to `"101"` throughout — real manager routing from Bitrix is not implemented (backlog).
- Phone normalization (`app/utils/phone.py`) targets Kazakhstan: outputs `7XXXXXXXXXX` (11 digits), converts leading `8` and bare 10-digit numbers, and **raises `ValueError`** on anything else. `Lead.phone` is `unique` — dedup/reactivation is handled in `LeadService.create_lead`.
- Migrations run automatically in Docker via the one-shot `migrate` service (`alembic upgrade head`), which `app`/`worker`/`beat` wait on. The base migration `e3f1a2b4c5d6` creates `leads`/`calls`; do not re-add a `create_all`. Alembic uses a sync driver (`psycopg2-binary`), the app uses `asyncpg`.
- Auth: management routers require the `X-API-Key` header (`app/security.py`); webhooks use `X-Webhook-Secret`; Bitrix uses its `application_token`. All **fail closed** in prod and fall open only when `DEBUG=true`. Tests neutralize auth via an autouse `_disable_auth` fixture in `conftest.py`.
- Asterisk `manager.conf`/`sip.conf` are gitignored and rendered from `*.conf.template` by `scripts/render_asterisk_config.sh` (secrets come from `.env`). See `DEPLOYMENT.md`.
- nginx terminates TLS and is the only public service; Postgres/Redis/app bind to loopback. Redis requires a password (`REDIS_PASSWORD`).

## Production-Readiness Fixes (v1.1)

### Manager Routing (from hardcoded "101")

**What was fixed**: The `dial_lead` task and beat scanner previously defaulted to extension "101". This has been replaced with explicit manager assignment:

- `dial_lead(lead_id, manager_extension)` now requires both parameters; no default.
- `scan_and_schedule_new_leads()` now skips leads without `assigned_manager_id` and logs a warning.
- Bitrix webhook `ONCRMLEADCALLADD` now requires `MANAGER_ID` field; returns 200 but skips dialing if missing.

**How to use**: Assign managers via:
1. Bitrix: send `MANAGER_ID` in the ONCRMLEADCALLADD webhook
2. API: `PATCH /leads/{id}/status` with `assigned_manager_id`

### Call Recording Paths

**What was fixed**: The `Call.recording_path` field is now populated from Asterisk:

- New webhook endpoint: `POST /webhooks/recording` accepts `{asterisk_unique_id, recording_path}`.
- Asterisk dialplan (`[autodialer]`, `[from-trunk]`) now posts recording paths after `MixMonitor` completes.
- `sync_call_to_bitrix` attaches the recording to Bitrix.

### WhatsApp Template Support

**What was fixed**: WhatsApp messaging now supports production-compliant HSM templates:

- `WhatsAppClient.send_template(template_name, language_code, parameters)` sends pre-approved templates.
- `NotificationService.send_lead_whatsapp(template_name=...)` uses templates when provided.
- Text fallback retained for testing but logs a warning (outside 24h service window, will be rejected by Meta).

### Bitrix Integration

**What was fixed**:
- `ONCRMLEADCALLADD` now respects `MANAGER_ID` and fails if not provided.
- `ONCRMLEADADD` now captures and stores `MANAGER_ID` as `assigned_manager_id`.
- Partial: one-way sync only (app → Bitrix). Two-way sync (Bitrix → app for call updates) is still backlog.

### Remaining Gaps (Backlog)

- **Inbound call queue targeting**: Still broadcasts all inbound to `Queue(managers)`. For skill-based routing, extend Asterisk dialplan to select queues per channel.
- **Two-way Bitrix sync**: Bitrix can update call results in its own CRM, but the app never learns about those updates. Requires inbound webhook handler for ONCRMCALLUPDATE (not yet implemented).
