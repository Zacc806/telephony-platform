# Production deployment

This is the hardened deploy path. The stack runs behind an nginx TLS proxy;
Postgres, Redis and the FastAPI app are not exposed to the public network.

## 1. Configure secrets

```bash
cp .env.example .env
```

Fill in **every** `CHANGE_ME_*` value with a strong secret
(`openssl rand -hex 32`). In particular, all of these are **required in
production** (the app fails closed without them):

- `POSTGRES_PASSWORD` / `DATABASE_URL` (same password in both)
- `REDIS_PASSWORD` / `REDIS_URL` (same password in both)
- `AMI_SECRET`
- `API_KEY` — management API auth (`X-API-Key` header)
- `WEBHOOK_SECRET` — Asterisk → app webhooks (`X-Webhook-Secret` header)
- `BITRIX_APPLICATION_TOKEN` — Bitrix24 outgoing-webhook auth
- `SIP_TRUNK_*` and `MANAGER_10X_SECRET` — Asterisk SIP credentials

Make sure `DEBUG=false`. When `DEBUG=true`, API-key / webhook / Bitrix auth all
fall **open** (local-dev convenience only).

## 2. Render Asterisk config

`asterisk/manager.conf` and `asterisk/sip.conf` are generated from
`*.conf.template` and are gitignored (they hold secrets):

```bash
./scripts/render_asterisk_config.sh
```

### Asterisk → app webhooks

`asterisk/extensions.conf` calls back into the app over the docker network:
`[from-trunk]` POSTs `/webhooks/inbound-call` (registers the lead) and reports
the queue outcome to `/webhooks/call-result`; `[autodialer]` POSTs the dial
result to `/webhooks/call-result`. These drive the repeat-contact regimen, so
without them outbound leads stall after the first attempt and inbound calls are
never captured.

Requirements:

- The `asterisk` container receives `WEBHOOK_SECRET` (set in `docker-compose.yml`
  from `.env`) and sends it as the `X-Webhook-Secret` header. It must match the
  app's `WEBHOOK_SECRET`.
- The dialplan uses the `func_curl` module (`CURL()`). Confirm it is loaded:
  `docker compose exec asterisk asterisk -rx "module show like curl"`.

## 3. Provide TLS certificates

Put `fullchain.pem` and `privkey.pem` in `nginx/certs/` — see
[`nginx/README.md`](nginx/README.md).

## 4. Start the stack

```bash
docker compose up -d --build
```

The one-shot `migrate` service runs `alembic upgrade head` automatically before
`app`/`worker`/`beat` start, so the schema is always current. No manual migration
step is needed.

## 5. Seed reference data

```bash
docker compose run --rm app python scripts/seed_tracking_numbers.py
docker compose run --rm app python scripts/seed_transition_rules.py
```

## Health checks

- `GET /health` — liveness (process is up).
- `GET /readyz` — readiness; returns 503 unless Postgres **and** Redis are
  reachable.

## Backup & recovery

All durable state lives in the `postgres_data` Docker volume (leads, calls,
tracking numbers, transition rules/logs). Redis holds only the Celery
broker/queue (transient) and `beat_schedule` is regenerable, so **Postgres is the
only thing that must be backed up.** Call recordings live in the
`asterisk_recordings` volume — back these up too if recordings are retained for
compliance.

**Backup (nightly, retain ≥14 days off-host):**

```bash
docker compose exec -T postgres \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom \
  > "backup-$(date +%F).dump"
```

Suggested target: **RPO ≤ 24h** (nightly dump), **RTO ≤ 1h**. For tighter RPO,
enable WAL archiving / a managed Postgres with PITR.

**Restore:**

```bash
docker compose up -d postgres
docker compose exec -T postgres \
  pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists \
  < backup-YYYY-MM-DD.dump
docker compose up -d            # bring app/worker/beat back
```

**Migration rollback:** the one-shot `migrate` service runs `alembic upgrade
head`. To undo the latest migration after a bad deploy:

```bash
docker compose run --rm app alembic downgrade -1
```

If a migration fails, `migrate` exits non-zero and `app`/`worker`/`beat` stay
down (they wait on `service_completed_successfully`) — fix forward or `downgrade`
before retrying `docker compose up`.

## Notes / remaining backlog

- Manager routing is explicit as of v1.1 (see below) — leads without an
  `assigned_manager_id` are skipped, not dialed on a default extension.
- Rate limiting defaults to 300 req/min per client IP (`RATE_LIMIT_PER_MINUTE`,
  Redis-backed, fails open if Redis is unavailable; 0 disables it).
- Skill-based inbound queue routing and two-way Bitrix sync remain backlog
  (Asterisk-dialplan-only and v1.2 respectively).

## Manager Routing (Fixed in v1.1)

Previously, all outbound calls defaulted to extension "101". This has been fixed:

- The `dial_lead` Celery task now requires an explicit `manager_extension` parameter (no default).
- The beat task (`scan_and_schedule_new_leads`) now **requires** each lead to have `assigned_manager_id` set before dialing. Leads without assignment are skipped with a warning.
- The Bitrix webhook `ONCRMLEADCALLADD` now respects the `MANAGER_ID` field and rejects calls without it.
- All inbound calls are routed through the generic `Queue(managers)` (Asterisk queue), which broadcasts to available managers. For skill-based routing, extend the dialplan to select specific queues.

**Configuration**: Ensure leads are assigned a manager via:
1. Bitrix webhook (`MANAGER_ID` field in ONCRMLEADCALLADD)
2. Manual assignment via PATCH `/leads/{id}/status` with `assigned_manager_id`

## Call Recording (Fixed in v1.1)

Recording paths are now captured:

- Asterisk dialplan (`[autodialer]` and `[from-trunk]` contexts) now post recording paths to `/webhooks/recording` after `MixMonitor` completes.
- The `Call.recording_path` field is populated from the webhook.
- `sync_call_to_bitrix` now attaches the recording to Bitrix via `telephony.externalcall.attachrecord`.

**Requirement**: The recording webhook requires the same `X-Webhook-Secret` as other Asterisk webhooks.

## WhatsApp Templates (Fixed in v1.1)

WhatsApp messaging now supports HSM (pre-approved) templates for production compliance:

- `WhatsAppClient.send_template()` sends Meta-approved templates (required for messages outside the 24-hour service window).
- `NotificationService.send_lead_whatsapp()` now accepts a `template_name` parameter.
- Free-form text messages are retained as a fallback for testing but generate a warning (will fail outside the 24h window in production).

**Configuration**: Create templates in Meta's WhatsApp Business Account and configure the template name in the notification task.

## Bitrix Integration (Partial Fix in v1.1)

Bitrix call sync now preserves `MANAGER_ID` from outgoing webhooks:

- `ONCRMLEADCALLADD` webhook now requires and respects `MANAGER_ID` (previously defaulted to "101").
- `ONCRMLEADADD` webhook now captures `MANAGER_ID` if present.
- One-way sync remains: app → Bitrix (call results) and leads → Bitrix. Inbound Bitrix call updates are not yet synced back (backlog for two-way sync).

## Inbound Call Routing (Unchanged)

Inbound calls continue to route through `Queue(managers)` broadcast to all available members. For channel-based or skill-based routing:

1. Create separate queues in `asterisk/queues.conf` (e.g., `[premium]`, `[standard]`).
2. Extend the `[from-trunk]` dialplan to select queues based on `${EXTEN}` (tracking number).
3. No app code changes needed — queuing is handled by Asterisk.
