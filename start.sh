#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -s ${CONTEXTFORGE_DASHBOARD:-frontend/dist}/index.html ]]; then
    echo "The dashboard build is missing. Run ./setup.sh first." >&2
    exit 1
fi
echo "Dashboard and API: http://127.0.0.1:${CONTEXTFORGE_PORT:-8000}"
exec scripts/serve.sh
