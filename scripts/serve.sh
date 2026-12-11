#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
if [[ ! -x .venv/bin/uvicorn ]]; then
    echo "Run ./setup.sh before starting ContextForge." >&2
    exit 1
fi

umask 077
if [[ -z "${CONTEXTFORGE_TOKEN:-}" ]]; then
    token_file=${CONTEXTFORGE_TOKEN_FILE:-.local/workspace-token}
    mkdir -p "$(dirname "$token_file")"
    if [[ ! -s "$token_file" ]]; then
        temporary_token=$(mktemp "${token_file}.XXXXXX")
        trap 'rm -f -- "$temporary_token"' EXIT
        .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > "$temporary_token"
        if ! ln -- "$temporary_token" "$token_file" && [[ ! -s "$token_file" ]]; then
            echo "Could not create $token_file. Supply CONTEXTFORGE_TOKEN or fix the token file." >&2
            exit 1
        fi
        rm -f -- "$temporary_token"
        trap - EXIT
    fi
    export CONTEXTFORGE_TOKEN
    CONTEXTFORGE_TOKEN=$(cat "$token_file")
    echo "Use the token in $token_file to sign in to the dashboard."
fi

exec .venv/bin/uvicorn backend.main:app \
    --host "${CONTEXTFORGE_BIND:-127.0.0.1}" --port "${CONTEXTFORGE_PORT:-8000}" \
    --workers 1 --limit-concurrency 32 --timeout-graceful-shutdown 15 \
    --no-access-log --no-proxy-headers
