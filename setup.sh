#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source scripts/env.sh

download_model=true
if [[ ${1:-} == --skip-model ]]; then
    download_model=false
    shift
fi
if (( $# )); then
    echo "Usage: ./setup.sh [--skip-model]" >&2
    exit 2
fi

if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo "The Python lock targets Linux x86_64." >&2
    exit 1
fi
if ! command -v node >/dev/null || ! command -v npm >/dev/null ||
   ! node -e 'const [major, minor] = process.versions.node.split(".").map(Number);
              process.exit((major === 20 && minor >= 19) || (major === 22 && minor >= 12) || major > 22 ? 0 : 1)'; then
    echo "Install Node.js 20.19+ (20.x) or 22.12+ and npm, then rerun setup." >&2
    exit 1
fi

if ! command -v uv >/dev/null; then
    if ! command -v python3 >/dev/null || ! python3 -m pip --version >/dev/null 2>&1; then
        echo "Install uv or provide Python 3 with pip to bootstrap it locally." >&2
        exit 1
    fi
    python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: \
        --target .local/bootstrap uv==0.13.10
fi
uv sync --locked
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run build
if "$download_model"; then
    .venv/bin/python -m scripts.model
fi
if ! command -v ollama >/dev/null; then
    echo "Install Ollama for local chat, or run the bundled service with Docker Compose."
fi
echo "Setup complete. Run ./start.sh to serve the dashboard and API."
