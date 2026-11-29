# Source from the repository root.
export UV_CACHE_DIR="$PWD/.local/cache/uv"
export UV_PYTHON_INSTALL_DIR="$PWD/.local/python"
export UV_PYTHON_BIN_DIR="$PWD/.local/bin"
export UV_TOOL_DIR="$PWD/.local/tools"
export HF_HOME="$PWD/.local/cache/huggingface"
export XDG_CACHE_HOME="$PWD/.local/cache"
export npm_config_cache="$PWD/.local/cache/npm"
export PATH="$PWD/.venv/bin:$PWD/.local/bootstrap/bin:$PATH"
export HF_HUB_DISABLE_TELEMETRY=1
export OMP_NUM_THREADS=2
export LANGSMITH_TRACING=false
export LANGCHAIN_TRACING_V2=false
export TOKENIZERS_PARALLELISM=false
