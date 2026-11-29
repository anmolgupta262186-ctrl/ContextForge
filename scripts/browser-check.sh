#!/usr/bin/env bash
# Run against disposable storage from the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
export CONTEXTFORGE_DATA=$(mktemp -d)
api_port=${CONTEXTFORGE_SMOKE_API_PORT:-18000}
ui_port=${CONTEXTFORGE_SMOKE_UI_PORT:-15173}
export CONTEXTFORGE_SMOKE_API="http://127.0.0.1:$api_port"
export CONTEXTFORGE_SMOKE_UI="http://127.0.0.1:$ui_port"
export CONTEXTFORGE_TOKEN=$(python -c 'import secrets;print(secrets.token_hex())')
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port "$api_port" --no-access-log >"$CONTEXTFORGE_DATA/backend.log" 2>&1 &
api_pid=$!
export CONTEXTFORGE_SMOKE_API_PID=$api_pid
echo "Disposable browser workspace: $CONTEXTFORGE_DATA"
(cd frontend && exec node --input-type=module -e '
import { createServer } from "vite";
const server = await createServer({ cacheDir: process.env.CONTEXTFORGE_DATA + "/vite-cache", server: {
    host: "127.0.0.1", port: Number(process.argv[1]), strictPort: true,
    proxy: { "/api": { target: process.env.CONTEXTFORGE_SMOKE_API, changeOrigin: false } },
} });
await server.listen();
server.printUrls();
' "$ui_port") >"$CONTEXTFORGE_DATA/vite.log" 2>&1 &
vite_pid=$!
trap 'kill "$api_pid" "$vite_pid" 2>/dev/null || true' EXIT
for i in {1..50}; do
    if ! kill -0 "$api_pid" "$vite_pid" 2>/dev/null; then
        tail -n 8 "$CONTEXTFORGE_DATA/backend.log" "$CONTEXTFORGE_DATA/vite.log" >&2
        exit 1
    fi
    if rg -q "Local:" "$CONTEXTFORGE_DATA/vite.log" && rg -q "Uvicorn running" "$CONTEXTFORGE_DATA/backend.log" && curl -fsS "$CONTEXTFORGE_SMOKE_UI/api/v1/health" >/dev/null 2>&1; then break; fi
    sleep 1
done
curl -fsS "$CONTEXTFORGE_SMOKE_UI/api/v1/health" >/dev/null
node scripts/ui-smoke.mjs "$@"
