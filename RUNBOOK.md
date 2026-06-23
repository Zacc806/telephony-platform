# Operations runbook

How to observe and troubleshoot the telephony platform in production. This stack
has no APM/Prometheus/Flower — observability is **health probes + container
healthchecks + stdout logs + DB pipeline queries**, plus two opt-in push signals
(Sentry, Telegram).

> Quick check: `./scripts/healthcheck.sh` runs the whole "is prod OK?" checklist
> in one shot and exits non-zero on failure. Run it from the deploy host.

## 1. Is it alive? — health endpoints

Defined in `app/main.py`:

```bash
curl https://your-host/health     # liveness: {"status":"ok"}
curl -i https://your-host/readyz  # readiness: 200 + {"ready":true,...}, else 503
```

`/readyz` checks **Postgres and Redis**; it's the one to wire into an external
uptime monitor. The `app` container also has its own healthcheck hitting
`/health` (`docker-compose.yml`).

## 2. Are the containers healthy?

All services run `restart: unless-stopped`; postgres/redis/app have healthchecks.

```bash
docker compose ps          # look for (healthy); watch for Restarting / Exit non-zero
docker stats --no-stream   # CPU / memory per container
```

If `migrate` didn't exit `0`, the schema may be stale — `app`/`worker`/`beat`
wait on it, so they won't start until it succeeds.

## 3. Logs

Everything logs to **stdout** at INFO (DEBUG if `DEBUG=true`):

```bash
docker compose logs -f app                 # API requests, AMI connect, readiness warnings
docker compose logs -f worker              # dial_lead, call-result processing — the lifecycle
docker compose logs -f beat                # the 60s scan tick
docker compose logs -f asterisk            # SIP / dialplan / webhook callbacks
docker compose logs --since 1h worker      # scoped window
```

The **worker** log is where the lead state machine actually plays out — start there.

## 4. Live system state — operator endpoints

All require the `X-API-Key` header.

```bash
# managers online / callers waiting in the Asterisk queue
curl -H "X-API-Key: $API_KEY" https://your-host/calls/queue-status

# inspect a lead
curl -H "X-API-Key: $API_KEY" https://your-host/leads/{id}

# manually correct a stuck lead's state
curl -X PATCH -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"status":"new"}' https://your-host/leads/{id}/status

# configured call-tracking numbers
curl -H "X-API-Key: $API_KEY" https://your-host/tracking-numbers
```

## 5. The pipeline — query the DB

The truest "is it working" signal is the lead state machine. Postgres binds to
loopback on the host.

```bash
PSQL="docker compose exec -T postgres psql -U $POSTGRES_USER -d $POSTGRES_DB -c"

# leads by status — healthy = movement, NOT a NEW backlog
$PSQL "SELECT status, count(*) FROM leads GROUP BY status ORDER BY 2 DESC;"

# call results in the last hour
$PSQL "SELECT coalesce(result::text,'pending'), count(*) FROM calls
       WHERE started_at > now() - interval '1 hour' GROUP BY 1 ORDER BY 2 DESC;"

# attempt distribution (regimen progress)
$PSQL "SELECT attempt_count, count(*) FROM leads GROUP BY 1 ORDER BY 1;"
```

## 6. Celery / beat

No Flower, but `celery inspect` works against the running worker:

```bash
docker compose exec worker celery -A app.worker.celery_app inspect active
docker compose exec worker celery -A app.worker.celery_app inspect scheduled
```

Beat runs one job — `scan_and_schedule_new_leads` every 60s (`app/worker.py`).
If its log goes quiet, no new leads get picked up. Tasks have
`task_track_started=True`; results expire after 3600s.

## 7. Push signals (opt-in)

- **Sentry** — exception aggregation/alerting. Off unless `SENTRY_DSN` is set in
  `.env` (`app/main.py`). Errors only (`traces_sample_rate=0.0`).
- **Telegram** — the worker auto-alerts a supervisor chat on **queue overflow**
  (10+ leads pending) via `send_telegram_alert`
  (`app/tasks/call_tasks.py`, `app/tasks/notification_tasks.py`). Needs
  `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`.

## Triage by symptom

| Symptom | First look |
|---|---|
| Leads pile up in `NEW` | `docker compose logs --since 10m beat` (tick alive?) + `worker` (dialing?) |
| `/readyz` returns 503 | `docker compose ps` — is postgres or redis unhealthy? |
| Outbound stalls after 1 attempt | result webhooks not arriving — `asterisk` logs + `func_curl` loaded + `WEBHOOK_SECRET` matches |
| Inbound calls not captured | `asterisk` logs for `[from-trunk]` POST to `/webhooks/inbound-call` |
| No calls connecting at all | `curl .../calls/queue-status`; AMI reachable? (`app` log "AMI not reachable") |
| App container restarting | `docker compose logs app`; did `migrate` exit 0? |

## "Is prod OK right now?" — one-liner

```bash
./scripts/healthcheck.sh
# or manually: docker compose ps (all healthy) → curl /readyz == 200
#   → leads-by-status shows movement, no NEW backlog → beat ticked in last 5m
```
