#!/usr/bin/env bash
# Use a project-local Neo4j distribution and write new results to a scratch path.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 || ( $# -eq 2 && $2 != --retrieval-only ) ]]; then
    echo "Usage: $0 OUTPUT [--retrieval-only]" >&2
    exit 2
fi
output=$1
if [[ -e $output || -L $output ]]; then
    echo "Output already exists: $output" >&2
    exit 2
fi
output=$(realpath -m -- "$output")
if [[ ! -d $(dirname -- "$output") ]]; then
    echo "Create the output directory first: $(dirname -- "$output")" >&2
    exit 2
fi
cd "$(dirname "$0")/.."
source scripts/env.sh
neo_home=${CONTEXTFORGE_FINAL_NEO4J_HOME:-"$PWD/.local/neo4j-dist/neo4j-community-5.26.34"}
java_home=${CONTEXTFORGE_FINAL_JAVA_HOME:-/usr/lib/jvm/java-21-openjdk-amd64}
if [[ ! -x $neo_home/bin/neo4j || ! -x $neo_home/bin/neo4j-admin || ! -x $java_home/bin/java ]]; then
    echo "Set CONTEXTFORGE_FINAL_NEO4J_HOME and CONTEXTFORGE_FINAL_JAVA_HOME to installed runtimes." >&2
    exit 2
fi
mode=(--live)
if [[ ${2:-} == --retrieval-only ]]; then mode=(); fi
work=$(mktemp -d)
cleanup() {
    if [[ -n ${neo_pid:-} ]]; then
        if [[ -n ${server_pid:-} ]]; then kill "$server_pid" 2>/dev/null || true; fi
        kill "$neo_pid" 2>/dev/null || true
        wait "$neo_pid" 2>/dev/null || true
    fi
    rm -rf "$work"
}
trap cleanup EXIT
mkdir -p "$work/conf"
export JAVA_HOME="$java_home" NEO4J_CONF="$work/conf"
cat > "$NEO4J_CONF/neo4j.conf" <<EOF
server.directories.data=$work/data
server.directories.logs=$work/logs
server.directories.run=$work/run
server.default_listen_address=127.0.0.1
server.bolt.listen_address=127.0.0.1:17688
server.http.enabled=false
server.https.enabled=false
server.memory.heap.initial_size=256m
server.memory.heap.max_size=512m
server.memory.pagecache.size=128m
dbms.usage_report.enabled=false
EOF
CONTEXTFORGE_NEO4J_PASSWORD=$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')
export CONTEXTFORGE_NEO4J_PASSWORD
"$neo_home/bin/neo4j-admin" dbms set-initial-password "$CONTEXTFORGE_NEO4J_PASSWORD" > "$work/admin.log"
"$neo_home/bin/neo4j" console > "$work/console.log" 2>&1 &
neo_pid=$!
for ((check=0; check<60; check++)); do
    if rg -q 'Started\.' "$work/console.log"; then break; fi
    if ! kill -0 "$neo_pid" 2>/dev/null; then
        tail -25 "$work/console.log" >&2
        exit 1
    fi
    sleep 1
done
if ! rg -q 'Started\.' "$work/console.log"; then
    tail -25 "$work/console.log" >&2
    exit 1
fi
# The launcher is itself Java. Measure the server child rather than its launcher.
server_pid=$(ps --ppid "$neo_pid" -o pid=,comm= | awk '$2 == "java" { print $1; exit }')
if [[ -z ${server_pid:-} ]]; then
    echo "Could not identify the disposable Neo4j process" >&2
    exit 1
fi
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.final "${mode[@]}" --neo4j-pid "$server_pid" --output "$output"
