#!/usr/bin/env bash
#
# Render Asterisk config files from templates, substituting secrets from .env.
# Run this once before `docker compose up` (the rendered files are bind-mounted
# into the asterisk container and are gitignored so secrets never hit version
# control).
#
#   ./scripts/render_asterisk_config.sh
#
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

# Only substitute the variables we expect, so any literal `$` in the configs
# (there are none today, but be safe) is left untouched.
VARS='${AMI_USERNAME} ${AMI_SECRET} ${SIP_TRUNK_HOST} ${SIP_TRUNK_SERVER} ${SIP_TRUNK_USERNAME} ${SIP_TRUNK_PASSWORD} ${SIP_TRUNK_FROM_USER}'
VARS="$VARS \${MANAGER_101_SECRET} \${MANAGER_102_SECRET} \${MANAGER_103_SECRET} \${MANAGER_104_SECRET}"
VARS="$VARS \${MANAGER_105_SECRET} \${MANAGER_106_SECRET} \${MANAGER_107_SECRET} \${MANAGER_108_SECRET}"

for name in manager pjsip; do
  tmpl="asterisk/${name}.conf.template"
  out="asterisk/${name}.conf"
  envsubst "$VARS" < "$tmpl" > "$out"
  echo "Rendered $out"
done

echo "Done. Remember: asterisk/manager.conf and asterisk/pjsip.conf are gitignored."
