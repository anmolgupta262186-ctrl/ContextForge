#!/usr/bin/env bash
# Run against disposable storage from the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
export CONTEXTFORGE_DATA=$(mktemp -d)
export CONTEXTFORGE_TOKEN=$(python -c 'import secrets;print(secrets.token_hex())')
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log >"$CONTEXTFORGE_DATA/backend.log" 2>&1 &
api_pid=$!
echo "Disposable browser workspace: $CONTEXTFORGE_DATA"
(cd frontend && exec node_modules/.bin/vite --host 127.0.0.1 --strictPort) >"$CONTEXTFORGE_DATA/vite.log" 2>&1 &
vite_pid=$!
trap 'kill "$api_pid" "$vite_pid" 2>/dev/null || true' EXIT
for i in {1..50}; do
    kill -0 "$api_pid" "$vite_pid"
    if curl -fsS http://127.0.0.1:5173/api/v1/health >/dev/null 2>&1; then break; fi
    sleep 1
done
curl -fsS http://127.0.0.1:5173/api/v1/health >/dev/null
node scripts/ui-smoke.mjs "$@"
