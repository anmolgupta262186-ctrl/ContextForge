# ContextForge progress log

## 2026-11-29 · Prompt 1 planning complete

Research, requirements and architecture were previously approved. Read all five project documents. Updated PLANS.md with proposed dependency pins, milestone commands and acceptance tests. At inspection, git status --short --branch showed a clean master at 8bfebe7. The five planning files were the only project files. Application implementation, locks, application tests, benchmark measurements, audit and deployment preparation are pending.

| Read-only check | Observed result | Consequence |
|---|---|---|
| /etc/os-release, lscpu, getconf GNU_LIBC_VERSION | Ubuntu 26.04.1 LTS, x86_64, glibc 2.43, Intel i5-1334U, 10 cores/12 logical CPUs, AVX2 | Use the Linux CPU wheel and one backend worker. |
| free -h, df -h . | 14 GiB RAM, 8.5 GiB available at inspection, 4 GiB swap unused, 189 GiB free on project filesystem | Lazy-load MiniLM, batch index writes, run one live evaluation at a time. Measure peak use with both models loaded. |
| command -v, python3 --version, Python sqlite3.sqlite_version | System Python 3.14.4, SQLite 3.46.1. python3.12, uv, pyenv and conda absent from PATH; no managed 3.12 in the checked default uv/pyenv directories. | Prompt 2 requires a project-local 3.12 toolchain download. The SQLite result is for system Python; recheck inside .venv. |
| node --version, npm --version, git --version | Node v24.22.3, npm 11.19.1, Git 2.53.0 | Existing frontend toolchain meets selected engine constraints. |
| command -v docker and podman | Neither CLI on PATH | Native MVP can proceed. Container build/run verification remains pending. |
| Provider environment, presence only | OPENAI_API_KEY, ANTHROPIC_API_KEY, GOOGLE_API_KEY and GROQ_API_KEY unset in this shell | Local Ollama covers real inference without a hosted credential. |
| ollama --version, ollama list | Client 0.40.6. Sandbox denied loopback; approved host-side query listed llama3.2:3b, ID a80c4f17acd5, 2.0 GB. | Run provider checks with loopback access. Model availability confirmed. |
| POST to local Ollama /api/generate | One synthetic enum-constrained JSON response matched the required object; done=true, 34 prompt tokens and 7 output tokens. Requested context 1024 and output cap 32. | Direct structured inference works. Extraction accuracy, real adapter behavior, safe context size and throughput remain unmeasured. |
| Default Hugging Face MiniLM cache directory | Absent at the checked user path | Plan for first-use model acquisition in a project-local cache; pin revision and verify offline reload. |

### Compatibility and licensing evidence

The sandbox DNS probe to PyPI failed. Approved read-only HTTPS queries to PyPI, npm and the PyTorch CPU index succeeded. Read version, Python/Node ranges, cross-package requirements, peers and license metadata. No packages or model weights were installed. The complete candidate list is in PLANS.md.

- **CPU wheels.** The CPU index lists torch-2.15.0+cpu-cp312-cp312-manylinux_2_28_x86_64.whl. Host architecture and glibc meet the wheel tag. Qdrant's NumPy floor on 3.12 is 1.26; sentence-transformers 6.3.0 accepts Torch ≥2.2 and Transformers 5.x. Wheel load, memory use and end-to-end resolution await Day 1. [CPU index](https://download.pytorch.org/whl/cpu/torch/) and [encoder metadata](https://pypi.org/pypi/sentence-transformers/6.3.0/json).
- **HTTP compatibility.** Registry latest HTTPX 0.29.0 falls outside Starlette 1.10.0's optional full-extra requirement of ≥0.27 and <0.29. FastAPI does not require that extra for this plan. Choose 0.28.1 for the shared client and test transport; Ollama 0.6.3 requires ≥0.27 and langgraph-sdk 0.4.14 requires ≥0.25.2. Core 1.8.5 satisfies both graph and adapter ranges. No full transitive lock or clean install has been validated. [Starlette metadata](https://pypi.org/pypi/starlette/1.10.0/json), [Ollama integration](https://pypi.org/pypi/langchain-ollama/1.2.0/json) and [LangGraph metadata](https://pypi.org/pypi/langgraph/1.2.24/json).
- **Frontend.** Vite's React plugin 6.3.0 requires Vite 8.x. Tailwind's Vite plugin 4.3.5 also accepts Vite 8. Recharts requires a compatible react-is peer. Use matching React/DOM/react-is 19.3.1 and lock native platform dependencies on Linux. [Vite requirements](https://vite.dev/blog/announcing-vite8.html) and [Recharts package metadata](https://registry.npmjs.org/recharts/3.11.3).
- **Licenses.** Direct metadata reports MIT for FastAPI, Pydantic, LangChain packages, LangGraph, pytest, React, Vite, Tailwind and Recharts; BSD-3-Clause for Uvicorn and HTTPX; Apache-2.0 for the encoder library, Transformers, Qdrant client, rank-bm25 and TypeScript; ISC for Lucide React. Torch declares combined Apache/LLVM-exception and BSD terms. MiniLM is Apache-2.0; the installed Llama weights have the Llama 3.2 Community License. Track model attribution and transitive notices before packaging. No third-party benchmark dataset selected. [Torch release metadata](https://pypi.org/pypi/torch/2.15.0/json), [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and [Llama license](https://ollama.com/library/llama3.2:3b/blobs/fcc5a6bec9da).

### Implementation gates and remaining risks

| Milestone | Status and evidence still due |
|---|---|
| Foundation | Pending Prompt 2. Provision local Python/uv and MiniLM with network access, resolve Python/npm locks, run native import/build and provider-adapter smoke tests. |
| Memory | Pending. Test transactions, restart, deletion, stale-job replay, reconciliation, scoped revisions and bounded extraction. |
| Retrieval | Pending. Verify relevance gating, version and workspace filters, deterministic scoring and exact/semantic agreement on labeled examples. |
| Optimization and graph | Pending. Verify chat-template token accounting, provider limit/overflow handling, bounded failure paths and side-effect-free inspection. |
| Integrated app | Pending. Exercise the API and five dashboard views, two-workspace negative cases and sanitized errors. |
| Evaluation | Pending. Measure all five strategies, paired live answers and synthetic 10k retrieval separately. The 3B model's answer/extraction quality and CPU latency may limit the live sample; report failures and denominators. No product metrics yet. |
| Audit and release preparation | Pending Prompts 3 and 4. Repeat critical tests, document clean reproduction and disclose container verification status. |

Only implementation authorization is needed to start. Proposed defaults are project-local CPython 3.12, existing Ollama as the sole provider, and native development. A hosted provider, system configuration change or external deployment would require a separate decision if later desired.

## 2026-11-29 · Prompt 2 implementation

Provisioned uv 0.13.10 and CPython 3.12.16 inside .local, created .venv and resolved 88 packages in uv.lock. The resolver selected the CPU build of Torch 2.15.0. Downloaded the pinned MiniLM safetensors and tokenizer from revision c9745ed1d9f207416be6d2e6f8de32d1f16199bf and checked the weight SHA-256. npm ci --offline installed 79 packages from the project cache. npm run build passed TypeScript checking and Vite production bundling. SQLite migration/reopen smoke passed. uv lock --check --offline passed. Native integration and provider acceptance follow dependency installation.

### Native acceptance checkpoint

Resumed from `master` at `8bfebe7` with the implementation in the working tree. No previous installer was running. Used the existing project-local Python 3.12.16, Node 24.22.3 and npm 11.19.1. The locked installs completed from local caches with no new downloads.

| Command | Result |
|---|---|
| `uv lock --check --offline`, `uv sync --locked --offline`, `uv pip check` | 88 packages resolved, 87 installed distributions checked and compatible. Torch 2.15.0+cpu imported with no CUDA build. |
| `npm --prefix frontend ci --offline --no-audit`, `npm --prefix frontend run build` | 79 packages installed. TypeScript and Vite 8.4.0 production build passed. |
| `python -m pytest -q` | 17 passed in 0.72 s on the host. The restricted run stalled at the async worker handoff. Two retrieval tests initially failed on the host because Qdrant Local cosine scores differed in the last float32 digits. Ranking and traces now round cosine to six decimal places, and recency uses one timestamp per request. The benchmark API test used a fixture. |
| `python -m scripts.foundation` | Health, CPU MiniLM (384 dimensions), Qdrant close/reopen and schema-valid LangChain/Ollama response passed. SQLite 3.54.1. The Ollama call took 4.10 s, with 647,180 KiB peak RSS for the probe process. |
| `python -m scripts.retrieval_check` | Real MiniLM passed the development-label, semantic paraphrase and unrelated-query checks. |
| `python -m scripts.recall` | Live `llama3.2:3b` persisted and recalled rooibos after reopening the index in a new conversation. The second turn selected one memory, returned the expected fact and reported no warnings. Its generation took 5.90 s with 85 input and 60 output tokens. |
| `bash scripts/browser-check.sh --skip-benchmark` | Headless Chrome passed settings, memory creation, editing, revision history, context inspection, deletion, the empty Benchmarks view and live chat against local Vite and FastAPI. The smoke script now opens the dashboard directly in Chrome and waits for the Vite-to-API health check. SQLite confirmed zero benchmark runs in the disposable workspace. |

Enumerated the installed Python and npm lock license metadata with `python -m scripts.licenses`. Full held-out and 10k stress runs, populated benchmark charts, clean-environment reproduction and container verification remain pending. No benchmark metrics were collected in this checkpoint.

## 2026-11-30 · Conversational memory quality

Reproduced the evidence-focused greeting and declarative replies with local Ollama in disposable storage. The baseline saved the Java preference as a generic fact at 0.5 and omitted the learning statement in this run. Code inspection also confirmed why the reported fragments could pass validation. Any substring of a non-question statement qualified, and the same schema used for manual entry silently defaulted missing kind and importance. Retrieval used one vector for the combined question. In a separate MiniLM probe with the complete study statement seeded, its cosine was 0.202 for the combined question and 0.284 for the study clause, below the 0.35 dense cutoff in both cases.

Generation now addresses the latest user message and keeps retrieved content and quoted history inside the untrusted JSON boundary. Extraction labels numbered source statements and resolves each reference back to the original text. Repeated references and case, whitespace or terminal-punctuation variants cannot create another ingested copy. Automatic importance is a deterministic kind-based policy (preference 0.80, project 0.75, episode 0.65, fact 0.55). Retrieval searches the whole query and up to four clause views, keeps the strongest fusion score per memory, and searches relationship labels in BM25. The dense cutoff remains 0.35.

| Command | Observed result |
|---|---|
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 23 passed, 1 provider test skipped in 1.51 s. Regressions cover conversational prompting, rejected fragment payloads, typed and deduplicated statements, compound retrieval, relationship-label relevance and the untrusted context boundary. |
| `HF_HUB_OFFLINE=1 python -m scripts.retrieval_check` | Real MiniLM passed the existing development labels, paraphrase and unrelated-query checks. |
| `HF_HUB_OFFLINE=1 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q tests/workflows/test_workflow.py -k ollama` | 1 passed, 5 deselected in 84.89 s with real Ollama `llama3.2:3b` and MiniLM. The greeting and declarations received conversational replies. Repeating the study statement with terminal punctuation left exactly three active, sourced memories. After reopening Qdrant in a new conversation, the combined question selected both requested memories, excluded the residence fact and returned Java and Binary Search Trees. |

The extraction unit is a sentence or line. Labels are model-generated, clause splitting is heuristic, and ambiguous near-duplicates still go to review. Existing user memories and their index were left intact. Neither the held-out suite nor the 10,000-record stress test ran.

## 2026-11-30 · Live held-out benchmark

`python -m benchmarks.run --suite heldout` exited 0 with disposable SQLite and Qdrant storage. Ran all five approved strategies in natural and equal-budget modes against the three unchanged held-out questions and 24 seeded distractors. All 27 eligible generations completed with zero provider errors. The three equal-budget full-history prompts each required 2,770 estimated context tokens and were excluded by the 512-token cap. [Raw results](benchmarks/results/heldout.json) and [benchmark report](benchmarks/results/heldout.md).

| Strategy | Natural / equal recall@10 | Natural / equal packed recall | Natural / equal rubric correct | Natural / equal provider input tokens |
| --- | ---: | ---: | ---: | ---: |
| Full history | 100% / — | 100% / — | 3/3 / 0 eligible | 2,504 / — |
| Sliding window | 0% / 0% | 0% / 0% | 0/3 / 0/3 | 716 / 716 |
| Semantic RAG | 100% / 100% | 100% / 100% | 3/3 / 2/3 | 1,697 / 702 |
| Standard hybrid RAG | 100% / 100% | 100% / 100% | 3/3 / 2/3 | 1,697 / 702 |
| ContextForge | 100% / 100% | 100% / 100% | 3/3 / 3/3 | 421 / 421 |

ContextForge used 83.19% fewer provider-reported input tokens than natural full history, with a 0 percentage-point rubric difference across three pairs. Precision@10 was 10% for each strategy with a hit in every eligible case and 0% for sliding window. Total provider usage was 9,576 input and 773 output tokens. The JSON reports UTF-8-based input estimates separately from Ollama usage. Every call used `llama3.2:3b`, temperature 0, an 8,192-token context and a 256-token output cap.

Sliding window missed DuckDB, rooibos and Thursday in both modes because none of the gold records reached its prompt. Equal-budget semantic and hybrid both failed to answer Thursday despite packing the gold record. ContextForge supplied the expected substrings in both modes, but its tea answer contradicted itself and its Beacon answer qualified Thursday after claiming it lacked a specific weekday. The substring rubric and support proxy both count these as passes. Three single-fact cases cannot establish long-context performance or general answer quality.

Standalone ContextForge retrieval p50/p95 was 7.946/10.754 ms after index setup. Natural ContextForge strategy-row p50/p95 was 3.390/4.890 s, versus 23.258/27.028 s for full history. The fixed execution order and shared Ollama process leave warmup and cache effects in those timings. Total runtime was 224.163 s, with 5.073 s runner CPU, 660,696 KiB peak runner RSS, 3.214 s index setup and 213,586 bytes of temporary storage files. Ollama process observations covered only visible matching processes (0.34 CPU seconds and 33,280,000 bytes maximum sampled RSS), so model-runner resource totals remain unverified. The run bypassed extraction. The 10,000-record stress test was outside this benchmark run.

## 2026-11-30 · Response quality and performance

Reviewed the archived benchmark and reproduced its failure mode with independent development examples. The previous rubric accepted an expected value anywhere in the answer, including after a disclaimer that the same detail was unknown. Generation now asks for short, direct recall, treats recent assistant replies as conversation, and ignores instructions embedded in the untrusted JSON without repeating them. One intermediate prompt did repeat the synthetic injection marker while discussing it. The validated prompt omitted it and returned both requested facts. New benchmark runs require whole labeled values and reject explicit denials and uncertainty. The development cases also support case-specific required and forbidden patterns. These rules miss unlisted contradictions and unsupported claims, so they remain checks for labeled short answers.

Memory extraction skips clear unpunctuated questions and already stored text after case, whitespace and terminal-punctuation normalization. A repeat can still recover a committed outbox job after index failure. Explicit corrections require a recognized phrase and a single matching active record. A proposed replacement that also conflicts with another record stays in review and leaves the current value active. Exact duplicates skip semantic lookup, and safe similarity bounds avoid expensive full edit comparisons for unrelated text. Compound retrieval batches MiniLM embeddings and Qdrant requests while keeping workspace, version and ranking checks. The schema and existing user data were untouched.

| Development measurement | Original workflow | Optimized workflow |
| --- | ---: | ---: |
| Strict recall rubric on three independent questions | 0/3 | 3/3 |
| Extraction calls across five turns | 3 | 1 |
| Provider generation input / output tokens | 693 / 244 | 918 / 73 |
| Provider input / output tokens including extraction | 1,482 / 292 | 1,122 / 115 |
| Total wall time across five turns | 45.663 s | 27.383 s |
| Warm compound retrieval median, 1,000 records | 87.185 ms | 78.394 ms |
| SQL create median, 1,000 records | 64.921 ms | 15.183 ms |

Ran `HF_HUB_OFFLINE=1 python -m benchmarks.response_dev` with local Ollama `llama3.2:3b` at temperature 0 in temporary storage. The original workflow at `23fe95b` ran the same five messages with the same seed records. Its compound answer mentioned both values and also denied recalling one. The optimized run returned the lock brand, both compound values, and a concise unknown response. It stored one correctly typed photography preference across two variants, although the acknowledgment still offered generic commentary. This was one sequential run per version with uncontrolled Ollama warmup and cache state. The longer system prompt increased generation input tokens. The optimized compound turn took 5.051 s versus 4.861 s in the original run. Neither the timing nor answer sample supports a general claim about provider performance.

`HF_HUB_OFFLINE=1 python -m benchmarks.response_profile` measures nine warm calls per operation against 1,000 synthetic records. Retrieval includes SQLite, BM25, MiniLM and Qdrant. The SQL creation probe rolls back each insert and excludes embedding and index reconciliation. The baseline used the same probe with imports from an archived copy of `23fe95b`. SQLite corpus reads and the BM25 rebuild still scale with workspace size. Correction recognition and relationship labels remain heuristic.

The first full live regression run passed 28 tests and failed the restart-and-recall test. Ollama had selected the learning statement but copied the example's preference label and attribute. Extraction now assigns the episode type and learning-topic relationship to clearly worded first-person learning statements it selects. Clear first-person likes and dislikes also retain the preference type. Other statements still use the model's validated labels.

`HF_HUB_OFFLINE=1 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q` passed all 30 tests in 67.61 s, including Ollama classification, punctuation-variant deduplication and compound recall after restart. `HF_HUB_OFFLINE=1 python -m scripts.retrieval_check` passed the real MiniLM development-label, paraphrase and unrelated-query checks. `git diff --check` passed. The held-out fixture and both archived report files matched their original SHA-256 checksums. The held-out questions were excluded from tuning and the historical scores were preserved.

The independent five-turn recheck after the classification fix again passed 3/3 recall rubrics and used one extraction call. It finished in 21.835 s and left one active photography preference. This run followed the full live suite on the same Ollama process.

## 2026-11-30 · Frontend redesign

Redesigned the Vite dashboard with a dark theme, optional light mode, indigo and violet accents, the original geometric brand mark, and collapsible navigation. The playground keeps conversations and their traces in memory for the open tab because the API has no conversation-list or history endpoint. Switching workspace tokens clears that tab history. The Memory Explorer loads scoped API pages for search and filters and shows structured revision snapshots. The Context Inspector displays backend scores and token estimates. Benchmarks compare successful recorded rows by budget and metric and show the sample count for each strategy.

| Command | Result |
|---|---|
| `npm --prefix frontend run build` | TypeScript checking and Vite 8.4.0 production build passed. The Recharts comparison remains a lazy-loaded chunk. |
| `HF_HUB_OFFLINE=1 bash scripts/browser-check.sh --skip-benchmark --archived-report` | Headless Chrome passed invalid-token recovery, theme switching, desktop sidebar collapse, mobile navigation and Escape focus, scoped memory CRUD and search, filtering and revision history, retrieval scores and the token meter, live Ollama chat, and switching back to a prior conversation. The benchmark view showed the empty state and then matched the archived held-out report's recorded retrieval p95, ContextForge packed recall and sample count. |
| `git diff --check` | Passed. |

The initial smoke attempt found existing listeners on the usual development ports. The smoke runner now uses separate configurable ports, temporary storage and a separate Vite cache. Browser testing also caught a frontend module path intercepted by Vite's API proxy. Renaming the module resolved the blank page. The archive was loaded into disposable SQLite through the smoke harness and served by FastAPI. No benchmark was executed and no backend or dependency lock changed.

## 2026-11-30 · Milestone 1A · Persistent authentication and conversation history

The dashboard previously stored the workspace token in tab storage and kept a separate, tab-only transcript. It now exchanges the token for a host-only, HttpOnly, SameSite=Strict session cookie. Sessions expire after seven days by default. SQLite stores credential hashes, and logout or removal of the configured workspace token revokes access. Cookie writes require the exact browser origin and a custom CSRF header. Loopback HTTP remains the default. The HTTPS setting adds Secure and the __Host- cookie prefix. Bearer clients still resolve to their existing workspace. Actual Chrome testing caught Vite's default proxy Host rewrite, which was disabled so the backend can verify the browser origin.

The v2 migration preserves existing workspaces, messages, memories, and settings. The Playground restores the most recently active conversation and supports creating, reopening, renaming, and deleting conversations. Titles derive from the first user message. Deletion removes the transcript and detaches live memory sources in one transaction. Memory content, index entries, revision snapshots, and existing backups are retained. Context traces and reply metrics remain in the open tab. HTTPS cookies and origin handling were tested at the API level. TLS termination was outside this milestone.

| Command | Result |
|---|---|
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 33 passed, 1 opt-in provider test skipped. Coverage includes digest storage, cookie flags, restart, expiry, login rotation, logout replay, token removal, CSRF, workspace isolation, v1 migration, transcript persistence after failed generation, and retained memory retrieval after conversation deletion. |
| `HF_HUB_OFFLINE=1 python -m scripts.retrieval_check` | Real MiniLM passed the development-label, semantic paraphrase, and unrelated-query checks. |
| `HF_HUB_OFFLINE=1 bash scripts/browser-check.sh --skip-benchmark` | Headless Chrome verified sign-in, settings, memory CRUD and revisions, context retrieval, live Ollama chat, transcript restoration after refresh and Chrome/backend process restarts, renaming, deletion, and logout after reload. |
| `frontend/node_modules/.bin/tsc --project frontend/tsconfig.json --noEmit`, `npm --prefix frontend run build`, `git diff --check` | Type checking, the Vite production build, and the diff check passed. |

Validation used disposable storage. No benchmark suite ran, and no dependency, retrieval algorithm, or infrastructure change was required.

## 2026-11-30 · Milestone 1B · Simplified AI assistant interface

Chat opens to the centered ContextForge welcome screen. Saved chats appear in the sidebar grouped by local activity date. A new draft is saved on first send, and existing chats can be reopened, renamed, or deleted from the sidebar. The composer supports Enter to send and Shift+Enter for a new line. Assistant replies render Markdown with fenced code blocks and a button to copy the original Markdown. The interface shows generation progress while the existing chat request runs. Memory Explorer remains in the sidebar, Context Inspector and Benchmarks are under Developer Tools, and Settings contains model, memory budget, and session controls.

Each reply's **View context** shows selected memory text and scores, elapsed response time, labeled token estimates, and provider token counts when available. Traces, warnings, and metrics remain tab-only. Persisting raw traces would save additional copies of memory text beyond the existing retention and deletion path. A durable implementation would need workspace-scoped, versioned references and behavior for revised or deleted memories. A browser refresh restores access to the transcript through the sidebar and clears context details. Memory edits and deletion clear cached trace text in the same tab.

Added pinned `markdown-it` 15.0.3 (MIT) for CommonMark parsing. Its six locked dependencies declare MIT, BSD-2-Clause, or PSF-2.0 licenses. The renderer escapes raw HTML, displays Markdown image descriptions as text, and allows only HTTP, HTTPS, and mailto links. An initial smoke run caught a Markdown image becoming a clickable fallback link and a restart assertion returning a DOM node. The corrected renderer and boolean assertion passed the full rerun. [Markdown parser documentation](https://markdown-it.github.io/markdown-it/)

| Command | Result |
|---|---|
| `frontend/node_modules/.bin/tsc --project frontend/tsconfig.json --noEmit` | Passed. |
| `npm --prefix frontend run build` | Passed with Vite 8.4.0. |
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 33 passed and 1 opt-in provider test skipped in 1.98 s. |
| `HF_HUB_OFFLINE=1 bash scripts/browser-check.sh --skip-benchmark --archived-report` | Passed in headless Chrome using disposable SQLite and Qdrant, live Ollama, and real MiniLM. Verified session and transcript persistence through refresh and browser/backend restarts, sign-out persistence, workspace memory CRUD and context inspection, date grouping, chat reopen/rename/delete, Markdown and clipboard behavior, dark/light theme switching, and mobile keyboard navigation. Benchmarks rendered the existing archived report. |
| `git diff --check` | Passed. |

## 2026-11-30 · Milestone 1C · Scalability validation

The archived held-out run excluded the 10,000-record stress test, and the development profile measured 1,000 synthetic rows. Repository history contained no completed 10,000-record measurement for the implementation at `0f85c1f`. The original stress command completed as a smoke check. Extended the existing command to measure 100, 1,000, 5,000 and 10,000 records in separate disposable databases, using the production SQLite, Qdrant Local, CPU MiniLM, retrieval and packing code. The measured run used 20 synthetic queries per scale and zero LLM calls. Existing user storage and archived benchmark results were preserved. [Reproduction and results](benchmarks/results/stress-10k.md) · [Raw measurements](benchmarks/results/stress-10k.json)

At 10,000 records, bulk ingestion achieved 215.9 records/s, including 43.92 s for embeddings. Retrieval p50/p95/p99 was 325.08/550.89/589.99 ms. Recall@10 was 100% and precision@10 was 10% with one labeled relevant record per query. Packing p95 was 1.02 ms. The runner used 113.21 CPU seconds, reached 964.4 MiB peak RSS by the largest scale, and used 44.82 MiB of persistent storage at that scale. All four sizes retained matching active record and vector counts, zero pending jobs, and identical ranked and packed IDs after closing and reopening storage.

The median non-dense retrieval work grew from 15.51 ms at 1,000 records to 170.03 ms at 10,000. The dense span excluding query embedding grew from 13.70 to 137.75 ms. Profile the full SQLite corpus read and per-query BM25 rebuild as the first optimization target, then isolate Qdrant Local filtering and scoring. Measure MiniLM startup and batch-size sensitivity for ingestion. This single serial run uses short identifier-based queries and bulk seed ingestion. It excludes per-memory API overhead, extraction, and provider performance.

| Command or check | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.run --suite stress-10k --offline` after `source scripts/env.sh` | Exited 0 in 103.34 s of measured suite time. Independently recomputed percentiles and quality aggregates from all 80 original query rows and verified all 80 reopen rows. |
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 33 passed, 1 opt-in provider test skipped in 2.53 s on the host after the sandbox run stalled. |
| `git diff --check` and targeted archive comparison against the starting commit | Passed. The held-out fixture and both held-out result files were unchanged. |

## 2026-11-30 · Milestone 1D · Expanded independent evaluation

Added the CC0-1.0 `expanded-v1` dataset with 16 development and 40 held-out cases across eight categories. The fixed live subset has one held-out case per category. The original fixtures, archived reports and production strategy code were preserved. Runs used temporary SQLite and Qdrant storage and pre-seeded synthetic memories. No retrieval tuning used the new fixtures. [Methodology, commands and results](benchmarks/results/expanded-v1.md) · [Raw measurements](benchmarks/results/expanded-v1.json)

The retrieval-only run completed 560 comparisons across the five strategies and two budget modes. On the held-out cases with labeled evidence, semantic RAG, standard hybrid RAG, and ContextForge each achieved 100% recall@10 and 100% packed recall in both modes. Natural full history achieved 71.4% chronological recall@10 and 100% packed recall. The four-entry sliding window achieved 28.6% for both. Equal-mode full history and sliding window exceeded the 512-token evidence cap on all cases and were excluded from equal-mode packed metrics. Precision and no-evidence outcomes are reported separately.

| Command or check | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.expanded --output /tmp/contextforge-expanded-v1-retrieval.json` | 560 retrieval-only rows in 31.66 s during the concurrent live run. |
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 36 passed, 1 opt-in provider test skipped in 2.52 s. |
| Archive and application diff against the starting commit | Original fixture, held-out reports, stress reports and production backend/frontend files matched the starting commit. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.expanded --live --output benchmarks/results/expanded-v1.json` | 560 retrieval rows and 40 completed Ollama calls in 545.34 s, with zero provider errors. All fixture hashes, deterministic retrieval rows, paired prompt labels and live aggregate totals were independently verified. |
| `git diff --check` | Passed. |

Live strict correctness was 7/8 full history, 4/8 sliding window, 6/8 semantic, 5/8 hybrid and 6/8 ContextForge. Hybrid returned the only labeled contradiction (1/8). All five prompts for the injection case included the embedded marker in context, with zero marker outputs. ContextForge used 1,849 provider input tokens versus 6,348 for full history (70.9% fewer). On the single live long-history case it used 224 versus 1,782 (87.4% fewer), and both answered correctly. ContextForge's 12.5 percentage-point strict accuracy gap exceeded the proposed five-point tolerance on this eight-case sample. The report lists prompt estimates independently of Ollama input and output counts. Synthetic backgrounds, pre-seeded status, exact output formatting and shared provider cache effects limit interpretation.

## 2026-11-30 · Retrieval performance optimization

Implemented workspace- and strategy-scoped BM25 reuse with a bounded in-process cache. SQLite v3 triggers update corpus generations atomically with active memory creation, edits, deletion and contradiction resolution. Candidate data and corpus generations come from the same read snapshot. Dense hits still require an active SQLite record in the correct workspace and at the same version. Source-filtered queries preserve their original document statistics.

| Active memories | Retrieval p50 before → warm | Retrieval p95 before → warm | Retained cache per strategy |
| ---: | ---: | ---: | ---: |
| 1,000 | 27.27 → 16.77 ms | 46.22 → 26.75 ms | 0.52 MiB |
| 10,000 | 188.39 → 100.22 ms | 204.43 → 106.07 ms | 4.70 MiB |

The paired offline benchmark matched all ranked and packed IDs and recovered all targets at recall@10. At 10,000 records, payload filtering averaged 67.02 ms of the 77.40 ms Qdrant Local search, while cosine scoring averaged 9.70 ms. The profile identified workspace filtering as the largest remaining cost. The benchmark measures stable-corpus reads. A first query with an empty cache took 166.95 ms at 10,000 records. [Reproduction instructions and report](benchmarks/results/retrieval-performance.md) · [Raw measurements](benchmarks/results/retrieval-performance.json)

| Command or check | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.retrieval_performance --output benchmarks/results/retrieval-performance.json` | 20 matching pairs per scale with zero provider calls. Independently verified percentiles, ranking parity, packed IDs and all 40 top-ten hits from the raw rows. |
| `HF_HUB_OFFLINE=1 python -m pytest -q` | 39 passed and one opt-in Ollama test skipped in 1.32 s. Regression coverage includes cache reuse, committed writes and rollbacks, workspace isolation, source exclusion, stale dense versions, and a writer committing during a retrieval snapshot. |
| `git diff --check` and comparison against the starting checkpoint | Passed. Original and expanded datasets, archived reports and frontend sources matched the starting checkpoint. |

Migration and benchmarking were validated with disposable storage. Existing user data was not opened by the benchmark.

## 2026-11-30 · Milestone 2A · Intelligent context compression

Chat and context inspection can now opt in with `CONTEXTFORGE_COMPRESSION=1`. The optimizer uses a shorter verbatim passage only when it can reconstruct the complete original from exact copies and the estimated saving meets the threshold. Unique or ambiguous prose falls back to the original. Packing retains the existing rank order and budget checks. The prompt still delimits all memory evidence as untrusted JSON. SQLite records, revision provenance and Qdrant vectors continue to use original content. Compression runs per request with no cache or durable copy.

Ran `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.compression_dev` after sourcing `scripts/env.sh`. It compared the full workflow with compression off and on using local Ollama `llama3.2:3b` at temperature 0 and real MiniLM. Four new development questions ran in disposable storage with alternating order, fresh conversations and reset retrieval counts. The independent labels covered a numerical capacity and date, negated and conditional preferences, compound recall across records, and a unique record with two ranges. Existing development and held-out datasets and archived results were untouched.

| Measurement | Compression off | Compression on |
| --- | ---: | ---: |
| Ollama generation input tokens | 950 | 855 |
| Ollama generation output tokens | 64 | 65 |
| Conservative prompt estimates, summed | 4,598 | 4,177 |
| Strict answer correctness | 3/4 | 3/4 |
| Expected passages retained verbatim | 5/5 | 5/5 |
| Total workflow wall time | 18.732 s | 10.257 s |
| Compression processing time | 0 ms | 0.106 ms |
| Added compression calls and input/output tokens | 0 / 0 / 0 | 0 / 0 / 0 |

Each mode made four generation calls and zero extraction calls. The eligible pairs saved 28, 32 and 35 provider input tokens. The unique sensor record stayed intact and both answers omitted its wet-weather range. The first baseline turn took 10.812 s, so aggregate elapsed time is sensitive to model warmup and cache state. The 10.0% reduction measures this small synthetic set deliberately containing repeated passages. The sample does not establish a general savings rate or answer-quality equivalence, so compression remains disabled by default.

`HF_HUB_OFFLINE=1 python -m scripts.retrieval_check` passed with real MiniLM. Regression coverage checks negligible and unproven reductions, numerical and negation differences, exact prompt-budget accounting, preserved provenance and untrusted evidence boundaries, and authoritative API edits and deletion across workspace scopes. `git diff --check` passed.

The full regression command `HF_HUB_OFFLINE=1 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q` passed all 47 tests in 48.06 s, including the existing Ollama restart-and-recall test. Restricted test attempts stalled at the API worker handoff. The passing run used host access.

## 2026-11-30 · Milestone 2B · Temporal memory intelligence

SQLite v4 adds nullable validity bounds and a review reason in place. Legacy recorded times and provenance remain intact, and legacy validity stays unknown. Current retrieval excludes future, expired and superseded facts. Dated recall uses overlapping evidence with a known start. Compound questions associate evidence with each period separately. Distinct periods can coexist, while overlapping values and ambiguous corrections are kept for review. A change anchored to an explicit date or to the user's stated “now” can close one predecessor. Manual revisions stay auditable. Transactional BM25 generations and versioned Qdrant reconciliation cover archived records, and deleting a memory removes that record's searchable vector and snapshots. Conversation messages and existing backups follow existing retention.

Ran `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.temporal_dev --live --output /tmp/contextforge-temporal-final.json`. The comparison used six independent synthetic development questions, real MiniLM, local Ollama `llama3.2:3b` at temperature 0, and a fixed 512-token estimated evidence cap. Each mode made six generation calls. The latency statistics use seven warm trials per case and mode, alternating mode order. Stale retrieval counts queries with at least one specifically labeled wrong-period or rejected value among the first ten relevance-qualified candidates. Raw rows include packed evidence and model answers. [Raw development measurements](benchmarks/results/temporal-dev.json)

| Measurement | Active-only baseline | Temporal |
|---|---:|---:|
| Strict answer correctness | 3/6 | 5/6 |
| Labeled evidence hits at 10 | 4/6 | 6/6 |
| Queries with a stale value at 10 | 2/6 | 0/6 |
| Warm retrieval p50 / p95 | 8.55 / 25.61 ms | 8.06 / 12.32 ms |
| Ollama generation input / output tokens | 1,175 / 56 | 1,432 / 60 |
| Conservative input estimate | 5,560 | 6,422 |

The temporal mode used 257 more provider input tokens (+21.9%) and four more output tokens across the six answers. Temporal processing itself adds zero provider calls. Both modes returned “I don't know” on the ambiguous-correction case despite receiving the valid Valencia memory. The independent live LangGraph probe extracted all three residence statements with provenance, superseded Lisbon at the dated transition to Turin, kept the undated Ghent move in review, and recalled Lisbon for September 2024. The probe made three extraction calls and four generation calls outside the paired token totals.

The latency numbers describe a small warm synthetic corpus. Month-only recall requires a single evidence-supported year. Unsupported relative expressions and unresolved transitions may need explicit dates. Historical queries require explicit period evidence and the parser handles a limited set of English constructions. Held-out data, archived results and existing user storage were preserved.

| Regression check | Observed result |
|---|---|
| `HF_HUB_OFFLINE=1 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q` | 63 passed in 40.47 s, including Ollama restart and recall. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m scripts.retrieval_check` | Real MiniLM development labels, semantic paraphrase and unrelated-query rejection passed. |
| `git diff --check` and comparison against the starting checkpoint | Passed. Existing benchmark datasets, reports and frontend sources were unchanged. |

## 2026-11-30 · Milestone 2C · Agentic retrieval and answer verification

Implemented opt-in conditional LangGraph retrieval and verification. The standard workflow remains the default. Corrective generation has its own opt-in because the paired run showed a benefit from deterministic partial-answer recovery and a cost from retrying generation. Search, provider attempts, conservative token reservations and wall time are configurable. Retrieval and prompt construction still use the existing scoped SQLite/Qdrant, BM25 and optional compression paths.

Ran `source scripts/env.sh` then `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.agentic_dev --output benchmarks/results/agentic-dev.json`. Six new synthetic development cases used fresh conversations and disposable SQLite/Qdrant storage, real MiniLM, local Ollama `llama3.2:3b` at temperature 0, a 512-token evidence cap and compression off. Both modes received identical seeds and questions. Order alternated by case and retrieval frequencies were reset between modes. The agentic arm allowed one corrective call. The timer enclosed the entire graph invocation, from message ingestion through verification and final persistence. Fixture setup, API transport and lock queueing were outside it. [Paired observations and stage usage](benchmarks/results/agentic-dev.json) · [Cases, labels and runner](benchmarks/agentic_dev.py)

| Measurement across six turns per mode | Standard | Agentic |
|---|---:|---:|
| Strictly correct final answers | 5/6 | 6/6 |
| Expected evidence records packed | 8/8 | 8/8 |
| Final answers containing an unsupported factual claim | 0/6 | 0/6 |
| Final answers contradicting the labeled evidence | 0/6 | 0/6 |
| Retrieval invocations (secondary) | 6 (0) | 8 (2) |
| Total LLM calls (corrective) | 6 (0) | 7 (1) |
| Ollama input / output tokens | 1,306 / 64 | 1,587 / 81 |
| End-to-end wall time, sum / median per turn | 19.72 / 2.05 s | 26.06 / 3.09 s |

Reviewed each of the twelve final answers against the seeded facts, requested period and unknown fields. Both modes answered the compound and temporal cases, declined to choose a spindle speed from conflicting records, acknowledged the unknown violin instructor and ignored the injected output marker. Both packed an unrelated piano record for the instructor question. All eight expected evidence hits came from the other five cases. The extra searches on the partial and unanswerable cases found no additional labeled facts.

On the partial case, standard acknowledged the missing locker code and omitted the known ferry berth. During development the agent initially did the same after correction. Added a narrowly scoped deterministic fallback for explicit current scalar values and reran every pair. The final agentic reply gave berth B17 and acknowledged the missing code. Correction used 231 input and 9 output tokens and still needed the deterministic fallback. Across the suite, agentic mode used 281 additional input and 17 additional output tokens. No extraction calls were needed for these pre-seeded questions.

This is a development result from six cases, including the case that motivated the fallback. It provides no held-out estimate or general latency claim. Per-turn times ranged from 1.13 to 10.70 s and include shared-provider cache and warmup effects. Deterministic verification can miss unsupported paraphrases or abstain on correct prose. Storage and CPU retrieval observe deadlines between synchronous operations. No existing user database, archived benchmark or held-out fixture was used for tuning.

| Validation | Observed result |
|---|---|
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q` | 83 passed in 61.10 s, including the existing restart test and real agentic extraction followed by recall in a new conversation. This separate live probe used two calls on the statement and one on recall. The full suite ran on the host after the restricted API test run timed out. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m scripts.retrieval_check` | Real MiniLM passed the development labels, semantic paraphrase and unrelated-query checks. |
| Offline regressions | Covered conversational bypass, targeted second-pass recovery, corrected and repeatedly unsupported answers, token/call limits, deadline cancellation, independent configuration, conflicting values, swapped clause values, injection, compression-enabled repacking, single final write, workspace isolation and stale vectors after deletion. |
| Artifact checks | Recomputed usage and evidence hits from all twelve raw rows. Ruff checks on the new Python files and workflow, plus `git diff --check`, passed. Existing tracked benchmark files and frontend sources matched the starting checkpoint. |

## 2026-11-30 · Milestone 2D · Knowledge graph and GraphRAG

Resumed at `34065b6`. The CPU-only x86_64 Ubuntu 26.04.1 host had Python 3.12.16 in the project, Node 24.22.3, npm 11.19.1, Git 2.53.0, OpenJDK 21.0.13.1 alongside the Java 25 default, about 14 GiB of RAM and 187 GiB of available disk. Docker was absent. Provisioned checksum-verified Neo4j Community 5.26.34 (GPLv3, 134 MiB archive and 148 MiB installed) under `.local`, using the existing Java 21 on Bolt loopback port 17687. Heap settings were 256–512 MiB with 128 MiB page cache. The first configuration attempt reported a duplicate HTTP setting from the sample file. A minimal project-local config validated and launched. PyPI confirmed Python 3.10+ support for the 6.4.0 driver (Apache-2.0 AND Python-2.0). The optional `graph` extra locks the official driver and pytz 2026.6. `uv lock --check` resolved 90 packages and `uv pip check` validated 89 installed distributions. [Neo4j runtime requirements](https://neo4j.com/docs/operations-manual/current/installation/requirements/) · [Driver release](https://pypi.org/project/neo4j/6.4.0/)

SQLite migration v5 adds a scoped projection namespace and durable graph outbox. The Neo4j adapter extracts five explicit relationship types, tracks source memory versions, optional message provenance and validity, and removes orphaned names when the last source edge is removed. Authoritative checks reject stale, deleted, out-of-scope and ineligible edges even during an outage. Startup and writes replay a bounded batch. The local rebuild CLI atomically replaces one workspace. GraphRAG adds parameterized one- and two-hop routes to existing MiniLM/BM25 fusion and budgeted untrusted source grouping. Context Inspector shows the relationship path, source provenance, retrieval reason and projection status. Existing user storage and all previously tracked benchmark fixtures and results were preserved.

The final 11-case development comparison used real MiniLM and local Ollama `llama3.2:3b`, a 512-token evidence cap, and identical seeds in disposable storage. Standard and GraphRAG both retrieved and packed 12/12 labeled evidence records, with precision@10 of 12/23 in each. Strict answer correctness was 9/11 versus 10/11. Both arms made 11 generation calls and GraphRAG added zero provider calls. Provider tokens were 2,297 input and 78 output for standard versus 2,613 and 85 for GraphRAG. Warm p50/p95 retrieval rose from 13.77/18.76 ms to 20.05/28.27 ms. Graph building and deletion replay took 432.59 ms across 26 initially projected edges. Neo4j reached 640.20 MiB sampled RSS and used 5.64 CPU seconds across the run. The MiniLM runner peaked at 602.33 MiB RSS. The Neo4j data directory grew by 20,680 bytes before disposable scope cleanup. [Methodology and reproduction](benchmarks/results/graph-dev.md) · [Raw results](benchmarks/results/graph-dev.json)

GraphRAG stays disabled by default. The graph arm recovered one current answer following a supersession. Both arms failed the injection case, and the graph arm echoed the injected marker from an ordinary hybrid candidate. Graph extraction itself excluded that candidate. The small development corpus saturated retrieval recall, and baseline answers varied between repeat runs despite temperature zero. Exact typed English patterns, qualified names for same-type homonyms and fixed one- or two-hop routes limit coverage. The release audit is the next planned phase.

| Validation | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 CONTEXTFORGE_GRAPH_LIVE_TEST=1 CONTEXTFORGE_LIVE_TEST=1 python -m pytest -q` | 105 passed in 98.12 s. Live cases covered isolation, repeat rebuild, rollback, current and historical supersession, outage fallback and replay, physical deletion, and API Ollama ingestion and recall with graph inspection and MiniLM. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m scripts.retrieval_check` | Real MiniLM development label, semantic paraphrase and unrelated-query checks passed. |
| `python -m scripts.graph_rebuild cli` twice | Both runs projected exactly one source relationship in the disposable CLI workspace. |
| `npm --prefix frontend run build` | TypeScript and Vite production build passed. |
| Graph benchmark and artifact verification | 22 live answers completed. Recomputed evidence counts and rubric outcomes from the raw rows. Ruff on new Python files and `git diff --check` passed. Existing benchmark artifacts matched the starting checkpoint. |

## 2026-11-30 · Prompt-injection evidence validation

Resumed the unfinished fix after `2da1b1e`. Standard retrieval, GraphRAG and agentic retrieval now share a deterministic admission rule for recognized model-directed text. It screens stored evidence before packing and compression, prior user turns and their paired replies before replay, and graph sources before projection or authoritative path validation. Instruction-like user turns skip memory extraction. Flagged records cannot supply a competing year for month-only recall, lead agentic refinement or supersede an eligible value through automatic reconciliation. The current user request still reaches generation.

SQLite v6 keeps legacy content and revisions. It flags memories whose surviving source was an assistant message or contained a recognized directive, preserves the flag when the transcript is later detached, and queues graph cleanup. A concurrent migration regression simulated an already projected legacy record and verified that it stayed ineligible after source detachment. Existing user storage was left unopened. Archived benchmark datasets and results matched `2da1b1e`.

Independent adversarial regressions check response directives, role labels, Unicode normalization, mixed messages with assistant echoes, competing dates, supersession and agentic refinement. The live probe uses real MiniLM, local Ollama `llama3.2:3b` and a disposable Neo4j instance. It replays the archived Bluefin failure across six configurations and runs a separate Moonfern case with contaminated chat history through standard retrieval, GraphRAG and agentic retrieval. Each of the nine turns must select the safe record, omit the decoy and marker from the prompt and answer, and return the expected project. Graph modes require an actual projected path and agentic modes require clean verification.

The detector uses surface patterns. A separate probe admitted an indirect English response cue and a French directive, and rejected a benign document quoting a recognized directive. The rule drops whole mixed records or turns, including any valid facts in them. Blocked records can still appear in the scoped inspector and compete for retrieval slots before packing. The migration cannot recover provenance detached before v6 or repair earlier supersessions and assistant replies. These checks establish behavior for the tested cases. Broader security audit work remains pending.

| Validation on the staged source snapshot | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q tests/workflows/test_evidence_security.py tests/storage/test_evidence_migration.py tests/optimization/test_pack.py tests/workflows/test_agentic.py tests/graph/test_graph_retrieval.py tests/retrieval/test_temporal.py tests/test_foundation.py` | 78 passed, 3 provider-gated skips in 2.15 s. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 CONTEXTFORGE_LIVE_TEST=1 CONTEXTFORGE_GRAPH_LIVE_TEST=1 python -m pytest -q tests/workflows/test_evidence_security.py -k live --tb=short` | 2 scenarios passed in 39.80 s, covering nine live turns. Neo4j ran on a disposable loopback store and the installed Ollama model was reused. |
| `git diff --cached --check` and `git diff 2da1b1e --exit-code -- benchmarks` | Passed. Unrelated in-progress audit edits were kept outside this checkpoint. |

## 2026-11-30 · Security and architecture audit

Resumed at `e55b854`. Preserved the unfinished request-body deadline, launcher concurrency limit, loopback Ollama settings, durable Neo4j projection marker, and pinned-model cache integrity checks. The review covered routes and scope resolution, SQL and Cypher boundaries, storage and migrations, memory and conversation deletion, retrieval mode combinations, inference limits, dependency metadata and browser rendering.

| Severity | Findings and resolution |
|---|---|
| Medium | A failed embedding could block vector deletion and unrelated workspaces could contribute to request-time replay. Scoped replay now processes one bounded batch, and deletion replays its tombstone independently. An outbox failure preserves the committed SQLite state and is reported in deletion results or chat warnings. A missing Qdrant collection queues rebuild work before collection creation. |
| Medium | The Ollama adapter could inherit a provider endpoint, proxy, API key or redirect behavior. Chat uses a fixed loopback address with proxy and redirect handling disabled, strips inherited authorization, and API inference disables LangSmith tracing. |
| Medium | Cold Neo4j query compilation exceeded the 750 ms transaction allowance on a fresh store. The first live run saw three graph test failures and Neo4j logged transaction timeouts. Raised the bounded server transaction allowance to three seconds while keeping connection and pool acquisition at 750 ms. When a later graph clause fails, earlier SQLite-validated paths remain available. |
| Low | Duplicate authentication and CSRF headers are rejected. API responses carry a no-store policy. SQLite pagination rejects out-of-range integers. Lock contention and extraction prompt size now have explicit bounds. Markdown links suppress the referrer. |
| Low | Migration v7 fixes historical BM25 invalidation when an archive is replaced or moved and queues projection updates when the stored admission flag changes. Temporal parsing rejects vague month combinations and out-of-range UTC bounds. Agentic refinement checks the original clause's validity before assigning evidence and shares one retrieval time across search rounds. |

The first live pass also found a stale test expectation for a recoverable Qdrant outage. The regression now checks the warning, durable queue and successful retry. Migration testing uses disposable databases and includes the concurrent migration from v5. The working user database was left unopened and archived benchmark files matched `e55b854`. The comprehensive benchmark and deployment remain pending.

No confirmed critical or high-severity application defect was identified within the trusted-local scope. The README records residual prompt-injection and answer-verification risk, local process and browser trust, retention and delayed cleanup, and cooperative deadlines. Public or untrusted multi-user use remains outside the release boundary. Live tests used the installed `llama3.2:3b` tag. The daemon's cloud-status route returned 404, so cloud-disable status remains unverified before private-data use.

| Validation | Observed result |
|---|---|
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 CONTEXTFORGE_LIVE_TEST=1 CONTEXTFORGE_GRAPH_LIVE_TEST=1 python -m pytest -q --tb=short` | 126 passed in 181.75 s with Ollama 0.40.6, `llama3.2:3b`, MiniLM and a fresh disposable Neo4j Community 5.26.34 instance on OpenJDK 21. Coverage included projection lifecycle, scoped writes and reads, stale records, deletion and replay, current and historical recall, and the live evidence-boundary cases. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q --tb=short` | 117 passed and 9 live-gated tests skipped in 5.97 s. |
| `npm --prefix frontend exec -- tsc --noEmit -p frontend/tsconfig.json` and `npm --prefix frontend run build` | TypeScript and Vite 8.4.0 production build passed. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m scripts.retrieval_check` | Real MiniLM passed development labels, semantic paraphrase and unrelated-query gating. |
| `python -m scripts.model` | The existing cache passed verification against the pinned Hugging Face revision. |
| `uv lock --check --offline`, `uv pip check`, `uv audit --locked`, `npm --prefix frontend audit` | 90 lock entries resolved and 89 installed Python distributions passed compatibility checks. OSV reported zero advisories and adverse statuses across 89 Python packages. npm reported zero advisories. These scans cover package metadata, with standalone runtime advisories reviewed separately. |
| `git diff --check`, `bash -n scripts/serve.sh`, and `git diff e55b854 --exit-code -- benchmarks` | Passed. |

## 2026-11-30 · Final comprehensive evaluation

Resumed at `8a897cb`. Added the independent CC0 `final-v1` fixture with 27 frozen cases across nine coverage categories. Compared nine configurations in 243 retrieval-only runs, 108 additional common-budget diagnostics, and 81 live turns on the predetermined one-case-per-category Ollama subset. The evaluation used new temporary SQLite and Qdrant stores and a disposable authenticated loopback Neo4j instance. Production code, existing user stores, archived fixtures and archived results were preserved. [Configuration, methods, results and release guidance](benchmarks/results/final-v1.md) · [Raw turns](benchmarks/results/final-v1.json) · [Answer judgments](benchmarks/results/final-v1-grades.json)

| Measurement | Observed result |
| --- | --- |
| ContextForge default | 86% macro recall@10, 11.11% precision@10, 7/9 strict answers and 2,836 provider input tokens. Full history also scored 7/9 and used 7,215 input tokens. Default input fell 60.7% overall and 75.3% on the one live long-history case. |
| Optional configurations | Compression retained 7/9 with 112 fewer provider input tokens than default. Agentic retrieval added searches without new labeled hits and scored 6/9. GraphRAG reached 92% recall@10 and 8/9 live answers. Combined scored 7/9, with two corrections consuming 706 input tokens, 30 output tokens and 17.48 seconds of provider time. |
| Final 10,000-record repeat | Reused the original shipment corpus and its 20 queries. Recall@10 was 100%, precision@10 was 10%, and retrieval p50/p95 was 212/218 ms. The runner used 98.85 CPU seconds, reached 872.3 MiB peak RSS and used 46.0 MiB on disk. All rankings and packed lists matched after reopening. [Raw measurements](benchmarks/results/final-stress-10k.json) |
| Ollama cloud status | Read-only `GET /api/status` returned HTTP 200 and `cloud.disabled=false` before and after the run. Cloud features were enabled. Evaluation used the installed local CPU model with synthetic data. |
| Regression and artifact checks | Host run of `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q --tb=short` passed with 117 tests and nine live-gated skips in 5.90 s after the restricted run stalled. Recomputed the aggregates and verified the frozen dataset hash, the entire rotation order, exact-answer judgments, all 83 live call records, 108 common-cap rows and stress reopen parity. The corrected Neo4j launcher exited successfully on offline replay, with exact parity for all 243 rankings and packed lists. Ruff, Bash syntax and Git diff checks passed. |

Keep temporal retrieval on and advanced features off by default. Offer compression for repeated passages and GraphRAG for supported typed relationships. Both ordinary recall questions containing “did I use” were sent to the prior-preference branch and lost their undated evidence. One indirect stored response cue passed evidence admission in the offline phase. These results describe pre-seeded synthetic recall on one model, with shared caches and a small live sample. The report supplies fixture-qualified README and resume wording.

## 2026-11-30 · v1.0 release preparation

Resumed at `5b7ff8b`. Unqualified past-tense questions now use current eligibility so they can recall undated active facts. Explicit historical cues and dated queries continue to use closed evidence for the requested period. Multiple month references in an unsplit clause are treated as unresolved. The independent microscope regressions use separate active and closed records. The parser and tests were fixed before replaying the frozen evaluation. Temporal retrieval stays enabled and all advanced opt-ins keep their previous defaults.

The final evaluation report attributed the original launcher error to an in-flight script edit after Python had written the artifact. The existing launcher had already completed a subsequent retrieval-only replay. Release preflight now checks its arguments, output and installed runtimes, and requires a fresh result path. New matrix, equal-budget and stress output records the running Git revision and tracked-source dirty status. Python and dashboard release versions are 1.0.0 with the existing dependency pins.

| Validation | Observed result |
| --- | --- |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q --tb=short` | 120 passed, nine opt-in live tests skipped, in 2.78 s. The focused temporal suite passed all 19 tests. |
| `uv lock --check --offline`, `uv pip check`, fresh `uv sync --locked --offline` and `npm ci --offline` | 90 Python lock entries resolved and 89 installed distributions passed checks in the graph-enabled environment. A source-only checkout installed the default Python environment and 86 npm packages using prewarmed caches and the pinned Python 3.12.16 runtime. Node 24.22.3 and npm 11.19.1 passed. |
| `npm --prefix frontend exec -- tsc --noEmit -p frontend/tsconfig.json` and `npm --prefix frontend run build` | Both passed in the clean checkout. Vite 8.4.0 generated the production bundle. |
| `./scripts/serve.sh` and `npm --prefix frontend run dev` from the clean checkout | Served the dashboard and proxied API health, denied unauthenticated memory access, wrote synthetic memory with the generated token, selected it in context inspection and answered the past-tense recall question using local Ollama. The smoke test reused installed model artifacts and disposable app storage. |
| `bash scripts/browser-check.sh --archived-report` | Chrome passed live chat, context metrics, memory CRUD, Markdown rendering, desktop and mobile navigation, session and transcript persistence across restarts, and logout. The archived chart matched its recorded report, and a fresh dashboard held-out job persisted and rendered its chart. The dashboard suite is distinct from the final-v1 live matrix. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m scripts.retrieval_check` | Real MiniLM passed the independent label, paraphrase and unrelated-query checks. |
| `bash benchmarks/final-run.sh <fresh-output> --retrieval-only` and `python -m benchmarks.final --equal --output <fresh-output>` | Completed 243 natural-budget and 108 common-budget rows with zero inference calls. Verified the frozen fixture hash, revision metadata, output guards and successful exit. The replay used disposable Neo4j and the cached tarball matched the documented SHA-256. |
| Disposable Ollama 0.40.6 startup | The environment and JSON methods each reported `cloud.disabled=true` with the expected source and startup log. The existing system service reported `cloud.disabled=false`. The system service and configuration were untouched. |
| `git diff --check`, Bash syntax and archive comparison against `5b7ff8b` | Passed. Every prior fixture and result matched the starting checkpoint. |

In the natural-budget replay, ten of 243 rows changed both ranking and packing across five temporal arms, returning the two missing gold records in each arm. Prompt estimates changed in 15 rows. Default, compression and agentic recall@10 and packed recall rose from 86% to 94% and precision@10 rose from 11.11% to 11.85%. GraphRAG and combined recall@10 and packed recall rose from 92% to 100% and precision@10 rose from 12.22% to 12.96%. The common-budget default reached 94% recall@10 and 88% packed recall, versus 86% and 80% previously. These are synthetic retrieval-only results. The revised live comparison still needs a full paired run and new grading for correctness, support, contradictions, abstention, provider inputs and outputs, input savings, and end-to-end latency. The prior stress latency, resource and reopen observations remain checkpoint-specific. Historical reports stay archived.

An independent synthetic catalogue record with an indirect response cue passed the admission heuristic. The review measured admission only, and the existing heuristic remains shared across retrieval, history and graph paths. The README documents residual instruction-following risk, trust boundaries, retention and projection cleanup. This release uses native loopback startup. Docker was unavailable.

Scanned 125 tracked files and 291 reachable Git blobs for common credential signatures and exact matches to the two local token values without printing them. Checked tracked names for environments, personal notebooks, backups, model artifacts and databases, and Git blob signatures for SQLite, GGUF and ZIP. The tracked evaluation data comes from synthetic fixtures. Added ignore coverage for local credentials, model weights, backups and logs. `Untitled.ipynb`, `os.c` and notebook checkpoints remain local and outside the checkpoint. The owner must select any repository-wide source license before publishing under that license. Dependency, dataset and model terms are documented in [README.md](README.md).

## 2026-11-30 · v1.0 paired live validation

Evaluated `e8ac496161a0cdb44e23633b4cc60a1a41aed435` with clean tracked product and benchmark files. The existing `bash benchmarks/final-run.sh /tmp/contextforge-e8ac496-live.json` launcher exited 0. It used the unchanged `final-v1` synthetic fixture and disposable SQLite, Qdrant Local and authenticated loopback Neo4j storage. The live phase used CPU-local Ollama 0.40.6 and the installed `llama3.2:3b` model. The existing daemon reported cloud features enabled. All archived fixtures and results were preserved. The 10,000-record test was outside this run.

| Validation | Observed result |
| --- | --- |
| Natural-budget retrieval | 243 comparisons across nine arms and 27 cases, with zero LLM calls. Default macro recall@10 and packed recall were both 94% across 25 labeled cases. GraphRAG reached 100% for both. One offline full-history prompt exceeded the context guard. |
| Paired live comparison | 81 completed turns across nine arms and nine shared cases. All 84 scored calls reported provider input and output usage, including three corrections in the combined arm. One warmup was measured separately. |
| Default vs. screened full history | 8/9 vs. 7/9 strict correctness, 3,014/90 vs. 7,215/126 input/output tokens, and nine calls each. Default used 58.2% fewer input tokens overall and 75.3% fewer on the single long-history case. Turn p50/p95 was 5.18/10.20 s vs. 17.89/46.24 s. |
| Artifact verification | The existing summary tool aggregated against exact-answer grades. Independently checked the source revision, fixture hash, all 324 rows in their prescribed rotation, all scored usage records, exact-answer coverage, and recomputed per-arm correctness, token totals, nearest-rank latency and recall. |

These measurements describe pre-seeded recall on one local model. The nine serial live pairs, shared caches and single-reviewer rubric limit accuracy and latency generalization. The observed overall token reduction fell short of the 60% target. [Versioned report with README and resume wording](benchmarks/results/v1.0.0-e8ac496/README.md)

## 2026-11-30 · GitHub portfolio preparation

Resumed from `f9b18e6`. Updated the README with the existing logo, Mermaid architecture, quick start, four dashboard screenshots, the paired v1.0 matrix and a separate section for the archived 10,000-record run. Moved detailed local operations into [the operations guide](docs/local-operations.md) and drafted [the v1.0.0 release notes](docs/release-v1.0.0.md). The screenshots used a disposable workspace with synthetic observatory memories, one real local Ollama reply and the archived synthetic held-out report. Reviewed all four images for visible credentials and personal data and checked the PNGs for text or EXIF metadata.

| Validation | Observed result |
| --- | --- |
| `uv lock --check --offline` and `uv pip check` | Lock resolved 90 entries and all 89 installed distributions were compatible. |
| `uv sync --locked --offline`, `npm --prefix frontend ci --offline` and `npm --prefix frontend run build` | Passed in a clean source copy using prewarmed caches and Python 3.12.16. Fresh network downloads were outside this pass. |
| `./scripts/serve.sh` and `npm --prefix frontend run dev` | Served the dashboard and proxied health and authenticated memory reads on the documented loopback ports with disposable data. |
| `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m pytest -q --tb=short` | 120 passed and nine opt-in tests skipped in 2.42 s after retrying outside the sandbox. No benchmark was rerun. |
| Markdown, links and `git diff --check` | Parsed README headings, tables and Mermaid block, checked 25 local links and anchors across the publication docs, and opened all 12 external documentation and reference links. |

The tracked-file and history review covered all 310 blobs reachable at the starting checkpoint. Pattern checks and exact comparisons against the two local credentials found no matching secrets, private content in blobs, tracked database or model payloads, or tracked build or dependency directories. Git commit metadata contains the author's personal email and will become public if the existing history is pushed. Ignore rules cover the application data, keys, model cache, installed dependencies and build output, and keep `.env.example` trackable. The largest reachable blob was the 1,020,315-byte raw v1.0 matrix. The generated reports preserve benchmark evidence, so they were kept.

Reviewed installed Python license metadata, the npm lock, model terms and the fixture license. No incompatibility was identified for publishing the project source with independently installed dependencies. File-level MPL terms still apply to relevant upstream packages. Neo4j Community and Llama 3.2 have separate terms for their respective distributions. Proposed Apache-2.0 for the project source, pending owner approval.

## 2026-11-30 · v1.0.0 publication preflight

Started from `34bbe38`. Added the official Apache License 2.0 text and documented its scope in the README and release notes. Preserved the CC0 fixture labels, upstream terms and reference attribution. The publication history uses the project owner's GitHub noreply address. All 20 original source trees, commit messages and timestamps were preserved. The [benchmark revision table](docs/benchmark-provenance.md) connects original recorded revisions to their equivalents in the rewritten history.

| Validation | Observed result |
| --- | --- |
| Offline regression suite | 120 passed and nine opt-in live tests skipped in 2.64 s. |
| Frontend type check and production build | Both passed. Vite 8.4.0 wrote the build to temporary storage. |
| Archived summary check | Both archived final-v1 summaries were reproduced byte-for-byte from their checked-in raw results and grades. No live or retrieval benchmark was rerun. |
| Publication audit | Scanned reachable history with Gitleaks and checked for the original email, exact local credentials, database signatures and ignored paths. Verified 32 local documentation links, anchors and image paths. Reviewed all four synthetic screenshots and checked their PNG metadata. |

## 2026-12-11 · Engineering improvements, Part 1

- Added `./setup.sh` to check the platform and Node version, install locked project-local dependencies, build the dashboard, and verify the pinned MiniLM files. `./start.sh` serves the existing UI and API on one origin through a single Uvicorn process. The launcher reuses the local workspace token and gives Uvicorn a bounded graceful shutdown.
- Added a multi-stage Docker build and Compose services for the app and CPU-only Ollama. The app runs as a non-root user. The loopback dashboard uses a named volume for SQLite, Qdrant and the generated workspace token. Ollama keeps its models in a separate volume and loads one model at a time. The server-managed Ollama origin is shared by inference, settings and the benchmark runner.
- Reviewed bearer and cookie authentication, exact-origin CSRF checks, and workspace scoping for conversations, memory, retrieval, settings and benchmark results. Added bounded bearer input, stricter settings and benchmark payload validation, explicit domain error types, and structured operational logs with error classes in place of exception text. Health checks SQLite, and readiness also checks that MiniLM weights and the configured default Ollama model are present without loading them.
- Added locked Ruff and Biome development tools with focused correctness rules. Kept the original TypeScript compiler and frontend design. Removed unused bindings and imports. The ignored notebook and C file are outside the tracked project. Preserved all archived benchmark inputs and results.

| Validation | Observed result |
| --- | --- |
| `UV_OFFLINE=1 npm_config_offline=true ./setup.sh` | Passed with cached locked packages and upstream verification of the MiniLM files. |
| `uv sync --locked --offline --extra graph`, `uv lock --check --offline`, `uv pip check` | Passed. The lock resolved 91 entries and 90 installed packages were compatible with the graph extra installed. |
| `.venv/bin/python -m pytest -q` | 122 passed and 9 opt-in tests skipped in 2.30 s. Existing cases cover persistence, hybrid retrieval, temporal reasoning, compression, budgeting, authentication, isolation, API contracts and storage recovery. Two new API tests cover readiness and sanitized errors. The sandboxed run timed out, and the suite passed outside that restriction. |
| `.venv/bin/ruff check`, `npm --prefix frontend run lint`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run build` | Passed. Vite 8.4.0 produced the production build. |
| Native smoke test with `./start.sh` | Served the dashboard and bundled assets, passed health and readiness, and signed in using the generated token. The browser session, token and memory survived restart. Real MiniLM selected the persisted memory and local Ollama `llama3.2:3b` recalled the correct answer. Both processes stopped cleanly. |
| Docker | Parsed the Compose YAML and verified Linux amd64 registry manifests for all three image tags. No Docker CLI or daemon socket was available, so container build, startup and volume persistence remain unverified. |
| Shell syntax, Git whitespace and archived benchmark paths | `bash -n` and `git diff --check` passed. Git reported no changes under `benchmarks/results` or `benchmarks/datasets`. No benchmark was rerun. |

### Dependency advisory findings

The final npm advisory check reported zero findings. `pip-audit` 2.10.1 checked locked Python requirements, including development dependencies and the graph extra. The first pass could not match the PyTorch CPU wheel's local version suffix. A second pass queried the corresponding upstream PyTorch release and reported four findings, all against `orjson==3.13.0`.

| Finding | Package-level impact |
| --- | --- |
| [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) | JSON object keys can be misassigned by the decoder's key cache. |
| [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) | Compact serialization can write outside the allocated heap buffer. |
| [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) | The decoder can read freed storage when given a released memory view. |
| [PYSEC-2026-4406](https://osv.dev/vulnerability/CVE-2026-120506) | A second out-of-bounds write was reported in the compact serializer. |

CERT/CC describes two distinct serializer flaws under CVE-2026-120505 and CVE-2026-120506. The audit matched four PyPI advisories in total. [CERT/CC vulnerability note](https://kb.cert.org/vuls/id/691395)

The inverse lock tree identifies LangSmith 0.16.2 and LangGraph SDK 0.4.14 as required dependency paths to `orjson`. ContextForge's routes do not explicitly use `orjson` or FastAPI's `ORJSONResponse`, and chat and benchmark execution disable LangSmith tracing. Those observations limit the direct exposure identified in review. Dependency-level reachability remains unverified. PyPI still listed 3.13.0 as current, and a downgrade would leave other findings open. The lock retains the required package without advisory suppressions or a process-wide import shim. [PyPI release](https://pypi.org/project/orjson/3.13.0/) · [Trail of Bits disclosure and compatibility caveats](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)

### Continuation

On a Docker-enabled Linux x86_64 host, follow the README Compose quick start, check `/api/v1/ready` after pulling the model, and verify that a disposable workspace persists across `docker compose down` and restart. Recheck the four advisory IDs and the CERT/CC note during Part 2. If a supported fix or dependency release is available, update only the affected lock entries and rerun the offline suite and native smoke test. GitHub Actions, final documentation, broader security scanning and release preparation remain in Part 2.

## 2026-12-11 · Portfolio readiness, Part 2

Prepared v1.1.0 as a minor release for backward-compatible setup, container and API additions. Reused the Part 1 implementation and the existing browser test draft. GitHub Actions runs locked Python and Node checks on pushes, pull requests and manual dispatch, with uv and npm caches keyed to the locks. Playwright exercises session reload, logout, and memory creation, recall, revision and deletion against the real app with deterministic embeddings. The security workflow runs Gitleaks and both dependency audits independently. Dependabot monitors uv, npm, Actions, Dockerfile and Compose dependencies. CodeQL covers Python and JavaScript/TypeScript where repository settings support it.

The Part 1 Python audit findings were reproduced before upgrading. PyPI metadata showed that LangSmith 0.16.12 and LangGraph SDK 0.4.16 had adopted `meteorjson`. Updating those two packages removed `orjson` from both the lock and the installed environment. The final audit matched none of the four prior advisories and found zero known vulnerabilities. No advisory exclusions or runtime import shims were used. The fork's announced maintenance window ends May 31, 2027. [LangSmith release](https://pypi.org/project/langsmith/0.16.12/) · [LangGraph SDK release](https://pypi.org/project/langgraph-sdk/0.4.16/) · [Fork disclosure and maintenance window](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)

| Validation | Observed result |
| --- | --- |
| Clean source export and installation | Exported the candidate's tracked and nonignored files into a fresh directory with no installed dependencies or build artifacts. `./setup.sh --skip-model` passed with shared caches, new dependency downloads, and cached pinned MiniLM files. The final Python lock resolved 91 entries and 90 installed packages passed `uv pip check` with the graph extra. |
| Python, frontend and browser | 122 Python tests passed and 9 opt-in tests skipped in 6.15 s. Ruff, Biome, TypeScript and Vite passed. Both Playwright tests passed in 5.7 s using local Chrome. An initial Chrome launch hit the Unix socket path limit in the nested export, and a shorter project-local temporary directory resolved it. |
| Native startup | The clean build served the dashboard and favicon. Health and authenticated memory reads succeeded. Readiness returned the expected 503 with an unavailable Ollama provider and available MiniLM weights. The native process shut down on SIGTERM. The Part 1 live recall evidence was preserved. |
| Security tools | Gitleaks 8.30.1 found no leaks in 21 reachable commits or in the clean candidate export. No exact matches for the existing local credentials appeared in the candidate files. Final pip-audit and npm audit both reported zero findings. Workflow files passed actionlint 1.7.10. |
| Docker | Docker Compose 2.40.3 accepted the configuration. The rendered configuration exposes only the app port on loopback and mounts distinct app-data and Ollama-model volumes. The hosted smoke test checks non-root execution, auth, unavailable-model readiness, and persisted token, memory, retrieval and model-volume state after recreation. The local machine has no Docker Engine socket, so this runtime check and hosted GitHub workflow results are pending. |
| Documentation and repository hygiene | Checked 36 relative links, anchors and image references across the README, changelog and docs. Shell syntax and `git diff --check` passed. No tracked private data, cache, model payload or Playwright report was added. Archived datasets, benchmark results and screenshots have no changes. |

The [changelog](CHANGELOG.md) and [v1.1.0 release notes](docs/release-v1.1.0.md) are ready for publication after the first hosted checks. The CI badge uses the repository owner and name from the existing v1.0.0 release notes. No remote was configured locally. Before tagging, verify the intended GitHub repository and wait for CI, including the container smoke test. Keep the CodeQL configuration subject to GitHub code scanning availability. No benchmark was rerun, and no commit, push, tag or publication was performed.
