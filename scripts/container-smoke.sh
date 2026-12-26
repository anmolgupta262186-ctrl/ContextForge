#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

export DOCKER_BUILDKIT=1
export CONTEXTFORGE_PORT=18080
export CONTEXTFORGE_MODEL=llama3.2:3b
export CONTEXTFORGE_OLLAMA_URL=http://ollama:11434
secret_override=""
compose=(docker compose --project-name "contextforge-smoke-$$" --project-directory . -f compose.yaml)
if [[ -n "${HF_TOKEN:-}" ]]; then
    secret_override=$(mktemp)
    cat <<'EOF' > "$secret_override"
services:
  app:
    build:
      secrets:
        - hf_token
secrets:
  hf_token:
    environment: HF_TOKEN
EOF
    compose+=(-f "$secret_override")
fi
api="http://127.0.0.1:${CONTEXTFORGE_PORT}/api/v1"
cleanup() {
    local status=$?
    if (( status != 0 )); then
        "${compose[@]}" ps || true
        "${compose[@]}" logs --tail=60 || true
    fi
    "${compose[@]}" down --volumes || true
    if [[ -n "${secret_override:-}" ]]; then
        rm -f "$secret_override"
    fi
}
trap cleanup EXIT

"${compose[@]}" config --quiet
"${compose[@]}" up --build --wait --wait-timeout 120
test "$("${compose[@]}" exec -T app id -u)" = 10001
test "$("${compose[@]}" port app 8000)" = "127.0.0.1:${CONTEXTFORGE_PORT}"
ollama=$("${compose[@]}" ps -q ollama)
docker inspect --format '{{json .HostConfig.PortBindings}}' "$ollama" |
    jq -e '(. // {}) | length == 0' > /dev/null
curl -fsS "http://127.0.0.1:${CONTEXTFORGE_PORT}/" | grep -F 'id="root"' > /dev/null
curl -fsS "http://127.0.0.1:${CONTEXTFORGE_PORT}/contextforge.svg" > /dev/null
curl -fsS "$api/health" | jq -e '.storage == "ready"' > /dev/null
test "$(curl -sS -o /dev/null -w '%{http_code}' "$api/conversations")" = 401
# The Ollama image runs for network and volume checks. No inference model is pulled.
test "$(curl -sS -o /dev/null -w '%{http_code}' "$api/ready")" = 503
curl -sS "$api/ready" |
    jq -e '.storage == "ready" and .embedding == "ready" and .provider == "model_missing"' > /dev/null
token=$("${compose[@]}" exec -T app cat /app/data/workspace-token)
memory=$(curl -fsS --max-time 60 -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' --data '{"content":"The observatory notebook has a green cover."}' \
    "$api/memories" | jq -er .id)
"${compose[@]}" exec -T ollama touch /root/.ollama/.smoke-volume
"${compose[@]}" down
"${compose[@]}" up --wait --wait-timeout 120
test "$("${compose[@]}" exec -T app cat /app/data/workspace-token)" = "$token"
"${compose[@]}" exec -T ollama test -f /root/.ollama/.smoke-volume
curl -fsS -H "Authorization: Bearer $token" "$api/memories/$memory" |
    jq -e --arg id "$memory" '.id == $id' > /dev/null
curl -fsS --max-time 60 -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' --data '{"query":"observatory notebook green cover"}' \
    "$api/context/retrieve" |
    jq -e --arg id "$memory" '(.selected | index($id)) != null and .pending_index_jobs == 0' > /dev/null
echo "Container health, loopback binding, authentication, persistent memory and retrieval passed."
