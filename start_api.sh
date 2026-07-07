#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
set -a
[ -f .env ] && source .env
set +a
# DASHBOARD_IP / DASHBOARD_PORT control where the API + dashboard listen;
# legacy API_HOST / API_PORT still work as fallbacks.
exec python3 -m uvicorn api:app \
  --host "${DASHBOARD_IP:-${API_HOST:-0.0.0.0}}" \
  --port "${DASHBOARD_PORT:-${API_PORT:-8000}}"
