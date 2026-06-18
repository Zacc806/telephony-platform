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

## Notes / remaining backlog

- `manager_extension` is still hardcoded to `"101"` (real manager routing from
  Bitrix is not implemented).
- Rate limiting defaults to 300 req/min per client IP (`RATE_LIMIT_PER_MINUTE`,
  Redis-backed, fails open if Redis is unavailable; 0 disables it).
