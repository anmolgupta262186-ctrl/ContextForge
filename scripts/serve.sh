#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
if [[ ! -x .venv/bin/uvicorn ]]; then
    echo "Set up the locked Python environment using README.md before starting ContextForge." >&2
    exit 1
fi
umask 077
mkdir -p .local
if [[ -z "${CONTEXTFORGE_TOKEN:-}" ]]; then
    if [[ ! -s .local/workspace-token ]]; then
        python -c 'import secrets; print(secrets.token_urlsafe(32))' > .local/workspace-token
    fi
    export CONTEXTFORGE_TOKEN
    CONTEXTFORGE_TOKEN=$(cat .local/workspace-token)
    echo "Use the token in .local/workspace-token to sign in to the dashboard."
fi
exec .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1 --limit-concurrency 32 --no-access-log
