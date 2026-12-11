#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
requirements=$(mktemp)
trap 'rm -f "$requirements"' EXIT
# PyPI advisories identify upstream Torch releases without the CPU wheel's local suffix.
# This audit input is metadata only. Installation continues to use the original lock.
uv export --locked --all-extras --no-hashes --no-emit-project --no-header |
    sed -E 's/^(torch==[0-9.]+)\+cpu/\1/' > "$requirements"
uvx --python 3.12.16 pip-audit==2.10.1 --no-deps --disable-pip -r "$requirements"
