# ContextForge

ContextForge retrieves prior facts from a local workspace and selects evidence for a bounded Ollama chat request. SQLite stores the authoritative records and revision history. A single FastAPI worker owns Qdrant Local. React accesses the engine through a loopback development proxy.

## Launch from the repository root

With the project environment provisioned and Ollama serving llama3.2:3b, run:

```sh
./scripts/serve.sh
```

In a second terminal:

```sh
source scripts/env.sh
npm --prefix frontend run dev
```

Open the loopback address printed by Vite. In Settings enter the token from the ignored file `.local/workspace-token`. Treat this token as a secret. For separate trusted workspaces, set CONTEXTFORGE_TOKEN to distinct comma-separated tokens before startup. Keep one backend worker per storage directory. Set CONTEXTFORGE_MODEL to another locally installed Ollama chat model only after verifying context and structured-output support.

## Provision on Linux x86_64

Run from the repository root using the existing system Python with pip and Node/npm. These commands install into the project:

```sh
source scripts/env.sh
python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --target .local/bootstrap uv==0.13.10
uv python install 3.12.16
uv sync --locked
python -m scripts.model
npm --prefix frontend ci
```

## Checks and evaluation

```sh
source scripts/env.sh
python -m pytest -q
python -m scripts.foundation
npm --prefix frontend run build
python -m benchmarks.run --suite heldout
python -m benchmarks.run --suite stress-10k
```

The foundation probe requires the downloaded MiniLM files and a running Ollama daemon. The held-out suite uses a small original labeled dataset and a substring answer rubric. Inspect individual answers when interpreting correctness and faithfulness. The stress suite indexes 10,000 synthetic records in its own temporary directory. Dashboard runs persist configuration and results in SQLite. Token estimates use UTF-8 byte lengths plus template allowances. Provider usage is reported separately. Deleting a memory removes its indexed vector and revision records. Original messages, previous answers and pre-existing backups can retain the same text.

Architecture, evaluation targets and implementation evidence are in ARCHITECTURE.md, SPEC.md and PROGRESS.md. Model artifacts stay outside Git. MiniLM uses Apache-2.0. The local Llama 3.2 model is subject to Meta’s Llama 3.2 Community License. Built with Llama. The scenario dataset is original and dedicated under CC0-1.0. [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [Llama license](https://ollama.com/library/llama3.2:3b/blobs/fcc5a6bec9da) · [Project inspiration](https://github.com/samarth1412/LLM-Context-Optimization-Engine)
