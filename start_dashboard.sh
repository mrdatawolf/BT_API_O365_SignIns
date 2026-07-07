#!/usr/bin/env bash
# Starts the API + dashboard server (via start_api.sh) if it isn't already
# answering on DASHBOARD_IP:DASHBOARD_PORT, then opens the dashboard in the
# default browser.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
set -a
[ -f .env ] && source .env
set +a

HOST="${DASHBOARD_IP:-${API_HOST:-0.0.0.0}}"
PORT="${DASHBOARD_PORT:-${API_PORT:-8000}}"
BROWSE_HOST="$HOST"
[ "$HOST" = "0.0.0.0" ] && BROWSE_HOST="127.0.0.1"
URL="http://$BROWSE_HOST:$PORT/dashboard/"

if ! curl -fsS -m 2 "http://$BROWSE_HOST:$PORT/health" > /dev/null 2>&1; then
    echo "Starting API server on $HOST:$PORT (log: dashboard.log)"
    nohup ./start_api.sh > dashboard.log 2>&1 &
    for _ in $(seq 1 30); do
        curl -fsS -m 2 "http://$BROWSE_HOST:$PORT/health" > /dev/null 2>&1 && break
        sleep 1
    done
fi

echo "Dashboard: $URL"
xdg-open "$URL" > /dev/null 2>&1 || open "$URL" > /dev/null 2>&1 || true
