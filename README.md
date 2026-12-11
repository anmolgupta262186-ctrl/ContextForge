<p align="center">
  <img src="frontend/public/contextforge.svg" alt="ContextForge logo" width="96" height="96">
</p>

<h1 align="center">ContextForge</h1>

<p align="center">Persistent memory and token-bounded context for local LLM chat</p>

[![CI](https://github.com/anmolgupta262186-ctrl/ContextForge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/anmolgupta262186-ctrl/ContextForge/actions/workflows/ci.yml) · [Changelog](CHANGELOG.md)

Long chat histories mix important facts with unrelated or outdated details. Sending the entire transcript consumes input tokens, while a sliding window can drop the facts a later question needs. ContextForge stores typed memories across conversations, retrieves evidence that fits the question and its time frame, and shows how that evidence was ranked and packed into the model prompt.

In the **v1.0 synthetic evaluation**, the default configuration used **58.2% fewer provider input tokens** than screened full history and answered **8/9** paired questions strictly correctly versus **7/9** for the baseline. It achieved **94% macro Recall@10** across 25 labeled retrieval cases. [Evaluation and raw data](benchmarks/results/v1.0.0-e8ac496/README.md)

## Core features

- **Memory with provenance and validity.** Extract structured facts from user turns, preserve revisions, send ambiguous updates to review, and retrieve past facts using supported time references. Search and edit records in Memory Explorer.
- **Hybrid ranking.** Fuse MiniLM vector search and BM25 with reciprocal rank fusion. Gate by relevance, then rank using relevance, importance, recency and capped retrieval frequency. Check indexed records against SQLite for workspace, version and validity.
- **Traceable prompt budgets.** Reserve room for instructions, the query, recent turns and the reply. The Context Inspector shows candidates, scores, packing decisions and estimated token counts. Chat also displays provider-reported input and output usage when available.
- **Recoverable storage.** Commit memory changes and index jobs together in SQLite. Replay pending jobs to reconcile Qdrant Local and the optional Neo4j projection.

## Architecture

```mermaid
flowchart LR
    UI["React dashboard"] --> API["FastAPI · workspace scope"]
    API --> W["LangGraph · bounded chat workflow"]
    W --> DB[("SQLite · messages, memories, revisions, jobs")]
    W --> R["Hybrid retrieval · MiniLM + BM25"]
    R --> DB
    R --> Q[("Qdrant Local")]
    DB -->|durable index jobs| Q
    R --> P["Prompt budget and evidence trace"]
    P --> L["LangChain adapter"]
    L --> O["Ollama · local Llama 3.2"]
    DB -.->|optional projection| G[("Neo4j Community")]
    R -.->|optional typed paths| G
    E["Benchmark runner · disposable stores"] --> W
```

| Layer | Stack |
| --- | --- |
| API and workflow | Python 3.12, FastAPI, Pydantic, LangGraph, LangChain, Ollama |
| Memory and retrieval | SQLite, Qdrant Local, sentence-transformers, CPU PyTorch, BM25, optional Neo4j |
| Dashboard | React, TypeScript, Tailwind CSS, Vite, Recharts, Lucide |

[Architecture and storage model](ARCHITECTURE.md) · [API and local operations](docs/local-operations.md)

## Quick start

### Native startup

Use Linux x86_64, Node 20.19+ (20.x) or 22.12+, npm, and either uv or Python 3 with pip. Setup installs the locked Python and npm dependencies, builds the dashboard, and verifies the pinned MiniLM model. The first run needs network access. The reference machine is CPU-only with 14 GiB RAM. Allow several gigabytes of disk space for dependencies and models. [Ollama installation](https://docs.ollama.com/linux) · [Vite runtime requirements](https://vite.dev/guide/)

```bash
./setup.sh
```

Keep a local Ollama daemon running in a separate terminal. Start it with `OLLAMA_NO_CLOUD=1 ollama serve` if needed. Then pull the default model and launch ContextForge. [Ollama cloud settings](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

```bash
ollama pull llama3.2:3b
./start.sh
```

Open [the dashboard](http://127.0.0.1:8000) and sign in using `.local/workspace-token`. Ctrl+C stops the dashboard and API together. Native memory is stored in `data/`. Use `./setup.sh --skip-model` for setup and offline tests when you only need the dependencies and dashboard build.

### Docker Compose

Use Docker Engine 28+ with Compose v2 on Linux x86_64. The dashboard is published on loopback. The bundled CPU-only Ollama service is reached over the Compose network. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/) · [Ollama Docker documentation](https://docs.ollama.com/docker)

```bash
docker compose up --build --wait
docker compose exec ollama ollama pull llama3.2:3b
docker compose exec app cat /app/data/workspace-token
```

Open [the dashboard](http://127.0.0.1:8000) and use the printed token. `docker compose down` stops the services and preserves the named memory and model volumes. Keep the memory volume to retain SQLite, Qdrant, and the workspace token.

To use an existing Ollama daemon that is reachable from the Docker bridge, start just the app.

```bash
CONTEXTFORGE_OLLAMA_URL=http://host.docker.internal:11434 docker compose up --build -d app
```

For either installation mode, `/api/v1/health` checks API and SQLite availability, while `/api/v1/ready` checks for the MiniLM weights and the default Ollama model as well. Both return HTTP 503 when a checked dependency is unavailable. Use **Memory Explorer** to add “The observatory field notebook has a green cover”, then ask “What color is the observatory field notebook cover?” in a new chat. Expand **View context** to see the selected evidence and token usage.

For frontend development, run `./scripts/serve.sh` and `npm --prefix frontend run dev` in separate terminals. [Environment settings](.env.example) · [Session and proxy setup](docs/local-operations.md#sessions-and-conversation-history)

## Screenshots

The app was captured in a disposable workspace with fictional observatory data and one local Ollama reply. The dashboard shows an [archived synthetic held-out run](benchmarks/results/heldout.md).

![Conversation with a recalled notebook fact, selected memories and provider usage](docs/screenshots/conversation.png)

| Memory Explorer | Context Inspector | Benchmark dashboard |
| --- | --- | --- |
| [![Searchable memory records with type, status and version](docs/screenshots/memory-explorer.png)](docs/screenshots/memory-explorer.png) | [![Candidate scores, ranking factors and token accounting](docs/screenshots/context-inspector.png)](docs/screenshots/context-inspector.png) | [![Archived held-out run with provider input tokens by strategy](docs/screenshots/benchmark-dashboard.png)](docs/screenshots/benchmark-dashboard.png) |

## v1.0 benchmark

The frozen `final-v1` fixture, evaluated at original source checkpoint `e8ac496` ([published equivalent](docs/benchmark-provenance.md)), compared **nine configurations across 27 synthetic cases** for **243 retrieval-only comparisons**. Each configuration then answered the same nine preselected cases, one per category, for **81 live benchmark turns**. The live run used Ollama with `llama3.2:3b` on an Intel Core i5-1334U CPU, with a fixed generation configuration and rotated strategy order.

| Configuration | Macro Recall@10 | Strictly correct | Provider input tokens |
| --- | ---: | ---: | ---: |
| Screened full history | 0% | 7/9 | 7,215 |
| Sliding window | 0% | 1/9 | 2,699 |
| Semantic RAG | 84% | 6/9 | 4,893 |
| Standard hybrid RAG | 84% | 6/9 | 4,932 |
| **ContextForge default** | **94%** | **8/9** | **3,014** |
| Compression | 94% | 8/9 | 2,902 |
| Agentic | 94% | 6/9 | 3,031 |
| GraphRAG | 100% | 9/9 | 2,997 |
| Combined | 100% | 7/9 | 4,010 |

Macro Recall@10 averages the fraction of labeled evidence retrieved per case over the 25 cases with gold evidence. The history baselines rank the ten most recent messages for this metric. Screened full history can still include older evidence in its prompt, and the fixture places gold evidence early. One retrieval-only full-history case exceeded its context guard. A single reviewer graded exact answers against frozen keys. Provider totals sum Ollama-reported input tokens for all scored attempts, including three corrective calls in the combined arm.

The default and screened full history made nine provider calls each. The default's **58.2%** input reduction fell short of the project's 60% target. Pre-seeded evidence excludes extraction cost. The nine serial pairs, synthetic cases, single reviewer, shared caches and one model and host limit what the results say about answer quality and latency in other settings. [Full methodology, grades, latency and reproduction](benchmarks/results/v1.0.0-e8ac496/README.md)

### Earlier 10,000-record scalability benchmark

At the earlier `8a897cb` checkpoint, a synthetic 10,000-record shipment benchmark found all 20 target records in the top ten, with retrieval p50/p95 of **212/218 ms** on CPU. It used exact shipment identifiers and made zero provider calls. Rankings and packed lists matched after reopening storage. These archived measurements cover retrieval and persistence. The v1.0 evaluation above used its own 27-case fixture. [Archived stress data](benchmarks/results/final-stress-10k.json) · [Archived methodology](benchmarks/results/final-v1.md)

## Configuration and verification

Temporal retrieval is enabled by default. Export optional flags in the API terminal before startup. [Environment template](.env.example) · [Advanced setup and bounds](docs/local-operations.md#optional-features)

| Flag | Behavior |
| --- | --- |
| `CONTEXTFORGE_COMPRESSION=1` | Collapses exact repeated passages in prompt evidence after checking the savings. |
| `CONTEXTFORGE_AGENTIC=1` | Enables bounded targeted evidence search and heuristic answer coverage checks. |
| `CONTEXTFORGE_AGENT_CORRECT=1` | Allows one corrective generation in agentic mode, subject to the configured limits. |
| `CONTEXTFORGE_GRAPHRAG=1` | Adds one- and two-hop typed Neo4j evidence with SQLite source checks. Requires the graph extra and a local Neo4j service. |

```bash
source scripts/env.sh
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q
npm --prefix frontend run build
```

The v1.1.0 candidate passed 122 Python tests, with 9 opt-in tests skipped, and two Playwright tests covering session persistence, logout and the memory lifecycle. Ruff, Biome, TypeScript and the production build passed. Hosted CI adds a CPU-only container smoke test that checks loopback binding, authentication, and memory persistence across container recreation. Docker runtime verification awaits the first hosted run or a Docker-enabled host. The dashboard also exposes separate `heldout` and `stress-10k` suites. [v1.0 matrix reproduction](benchmarks/results/v1.0.0-e8ac496/README.md#reproduce) · [Validation log](PROGRESS.md)

## Security and privacy

The v1.1.0 lock removes `orjson` through compatible LangSmith and LangGraph SDK updates. Both now use the upstream-maintained `meteorjson` fork, whose announced maintenance window ends May 31, 2027. See the release notes for audit scope and remaining limitations. [v1.1.0 release notes](docs/release-v1.1.0.md) · [Fork maintenance window](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/#what-happens-after-the-maintenance-window-closes)

- The demo assumes a trusted local machine and browser profile. The server derives workspace scope from the credential, and browser sessions use an HTTP-only cookie. Treat the bearer token as full workspace access. The local login lacks per-client rate limiting.
- SQLite stores conversations and memories locally. Deleting a memory removes the record and revisions and queues any pending projection cleanup. Source messages, generated replies, open tabs, local journals and backups can retain copies. Application deletion provides no physical-erasure guarantee.
- Stored evidence is screened and treated as untrusted data. Indirect or paraphrased instructions can pass the heuristic, and generated answers can be unsupported. Use synthetic or trusted inputs to demonstrate the app.
- The model adapter calls loopback Ollama. The daemon controls its own cloud settings. Verify cloud disablement before using private data. The v1.0 evaluation used an installed local model on a daemon with cloud features enabled.

[Trust boundaries, deletion and cloud checks](docs/local-operations.md#security-and-data-retention)

## Acknowledgments and licensing

The project was inspired by Samarth's **LLM Context Optimization Engine**. ContextForge implements its own scoped storage, temporal eligibility, prompt traces and evaluation. [Reference project](https://github.com/samarth1412/LLM-Context-Optimization-Engine)

Explicitly labeled original benchmark fixtures use CC0-1.0. ContextForge source is licensed under [Apache License 2.0](LICENSE). Dependencies and models retain upstream terms. MiniLM uses Apache-2.0, the separately downloaded Llama 3.2 model uses Meta's Community License, and the optional Neo4j Community server uses GPLv3. Built with Llama. [CC0](https://creativecommons.org/publicdomain/zero/1.0/) · [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [Llama 3.2 terms](https://ollama.com/library/llama3.2:3b/blobs/fcc5a6bec9da) · [Neo4j terms](https://neo4j.com/licensing/)
