#!/usr/bin/env bash
#
# Production health check — runs the "is prod OK right now?" checklist in one shot.
#
# Usage:
#   ./scripts/healthcheck.sh                 # uses BASE_URL=http://localhost:8000
#   BASE_URL=https://your-host ./scripts/healthcheck.sh
#
# Reads API_KEY / POSTGRES_USER / POSTGRES_DB from .env automatically.
# Exits non-zero if any critical check fails (suitable for cron / uptime probes).

set -uo pipefail
cd "$(dirname "$0")/.."

# --- config -----------------------------------------------------------------
BASE_URL="${BASE_URL:-http://localhost:8000}"
if [ -f .env ]; then
  # Pull the few values we need without exporting the whole secrets file.
  API_KEY="${API_KEY:-$(grep -E '^API_KEY=' .env | cut -d= -f2-)}"
  POSTGRES_USER="${POSTGRES_USER:-$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2-)}"
  POSTGRES_DB="${POSTGRES_DB:-$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2-)}"
fi
API_KEY="${API_KEY:-}"
POSTGRES_USER="${POSTGRES_USER:-telephony}"
POSTGRES_DB="${POSTGRES_DB:-telephony}"

fail=0
green() { printf '\033[32m%s\033[0m\n' "$1"; }
red()   { printf '\033[31m%s\033[0m\n' "$1"; }
hdr()   { printf '\n\033[1m== %s ==\033[0m\n' "$1"; }

psql_q() {
  docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c "$1" 2>/dev/null
}

# --- 1. containers ----------------------------------------------------------
hdr "1. Containers"
docker compose ps
if docker compose ps --status running | grep -q .; then
  if docker compose ps | grep -qi 'unhealthy\|restarting\|exit [^0]'; then
    red "  ! some container is unhealthy/restarting/exited non-zero"; fail=1
  else
    green "  ok: containers up"
  fi
else
  red "  ! no running containers"; fail=1
fi

# --- 2. liveness & readiness ------------------------------------------------
hdr "2. Health endpoints ($BASE_URL)"
if curl -fsS "$BASE_URL/health" >/dev/null 2>&1; then
  green "  ok: /health"
else
  red "  ! /health unreachable"; fail=1
fi

ready_body=$(curl -fsS "$BASE_URL/readyz" 2>/dev/null)
ready_code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE_URL/readyz" 2>/dev/null)
if [ "$ready_code" = "200" ]; then
  green "  ok: /readyz -> $ready_body"
else
  red "  ! /readyz returned $ready_code -> ${ready_body:-<no body>}"; fail=1
fi

# --- 3. lead pipeline -------------------------------------------------------
hdr "3. Lead pipeline (leads by status)"
status_counts=$(psql_q "SELECT status, count(*) FROM leads GROUP BY status ORDER BY 2 DESC;")
if [ -n "$status_counts" ]; then
  echo "$status_counts" | sed 's/|/\t/' | sed 's/^/  /'
  new_count=$(psql_q "SELECT count(*) FROM leads WHERE status='new';")
  new_count="${new_count:-0}"
  if [ "$new_count" -ge 10 ]; then
    red "  ! ${new_count} leads stuck in NEW (>=10) — beat/worker may not be dialing"; fail=1
  else
    green "  ok: ${new_count} leads in NEW backlog"
  fi
else
  red "  ! could not query leads table"; fail=1
fi

# --- 4. recent call results -------------------------------------------------
hdr "4. Call results (last hour)"
calls=$(psql_q "SELECT coalesce(result::text,'pending'), count(*) FROM calls WHERE started_at > now() - interval '1 hour' GROUP BY 1 ORDER BY 2 DESC;")
if [ -n "$calls" ]; then
  echo "$calls" | sed 's/|/\t/' | sed 's/^/  /'
else
  echo "  (no calls in the last hour)"
fi

# --- 5. beat tick -----------------------------------------------------------
hdr "5. Beat scheduler (last scan in logs)"
last_scan=$(docker compose logs --since 5m beat 2>/dev/null | grep -i 'scan_and_schedule_new_leads\|Scheduler:' | tail -1)
if [ -n "$last_scan" ]; then
  green "  ok: beat active in last 5m"
  echo "  ${last_scan}"
else
  red "  ! no beat activity in last 5m — leads won't be picked up"; fail=1
fi

# --- 6. manager queue (optional, needs API_KEY) -----------------------------
hdr "6. Asterisk queue status"
if [ -n "$API_KEY" ]; then
  q=$(curl -fsS -H "X-API-Key: $API_KEY" "$BASE_URL/calls/queue-status" 2>/dev/null)
  if [ -n "$q" ]; then green "  ok: $q"; else echo "  (queue-status unavailable — AMI may be down)"; fi
else
  echo "  (skipped — set API_KEY to check)"
fi

# --- verdict ----------------------------------------------------------------
hdr "Verdict"
if [ "$fail" -eq 0 ]; then
  green "ALL CRITICAL CHECKS PASSED"
else
  red "ONE OR MORE CRITICAL CHECKS FAILED"
fi
exit "$fail"
