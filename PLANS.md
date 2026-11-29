# ContextForge — Proposed seven-day implementation plan

Status: draft milestone outline, pending Codex Prompt 1 environment inspection and user approval of execution. Seven days is a target, not a guarantee. Codex should expand each milestone into concrete tasks, dependencies, commands, acceptance criteria and risk mitigations without implementing during planning.

| Day | Milestone | Acceptance criteria |
|---|---|---|
| 1 | Environment and foundation | Inspect runtimes, confirm dependency resolution strategy, select real LLM provider or identify credential blocker; after implementation approval create isolated environment, scaffold, schema and tests; smoke test imports and health. |
| 2 | Memory ingestion and storage | Persistent SQLite + Qdrant; structured extraction adapter and fixtures; CRUD; provenance; exact/near duplicate and simple conflict handling; restart and deletion tests; index reconciliation tests. |
| 3 | Hybrid RAG and scoring | MiniLM CPU embeddings, BM25, RRF, normalized custom scoring and explanations; deterministic ranking tests and scoped retrieval; labeled fixture evaluation. |
| 4 | Context optimizer and LangGraph | Dynamic budgets, accurate or labeled estimated token counting, bounded conditional graph, response adapter, error handling; tests for overflow, duplicates, ambiguous updates and malicious memory text. |
| 5 | Backend and React frontend | REST API, local workspace isolation, Playground, Memory Explorer, Context Inspector, Benchmark and Settings views; real data wiring, CRUD, chat, trace and loading/error states; API/UI smoke checks. |
| 6 | Evaluation and optimization | Five strategies, fixed splits and metrics; 10k CPU stress dataset; provider-backed answer evaluation if configured; compare quality, cost, latency and overhead; charts from actual results. |
| 7 | Audit, reproducibility and portfolio | Unit/integration/end-to-end checks; security review, clean environment verification; Docker prep if available; README, architecture diagram, screenshots, API docs, real metrics, limitations, resume bullets and interview notes. |

## Critical gates
- Planning prompt: no installs or application code; revise this plan with observed environment constraints and exact dependency approach.
- Implementation prompt: approved scope only; project-local installation, milestone tests, update PROGRESS.md, Git checkpoints after successful milestones. No external push/deploy.
- Audit prompt: rerun tests, review workspace isolation, injection boundaries, deletion/index consistency, token accounting, provider failures, benchmark validity and performance. Record actual failures and fixes.
- Deployment preparation prompt: reproduce from documented steps, test Docker if available, otherwise disclose; no external deployment or push without approval.

## Risk and fallback
Python/Node compatibility: inspect first, choose isolated compatible runtime, ask before system changes. Provider credentials: real generation requires user-selected available provider or working local model; mock-based tests are not real evaluation. CPU/time: cap benchmark LLM calls, use batch embeddings and synthetic 10k retrieval tests; record limits rather than invent metrics. Prioritize memory CRUD, hybrid retrieval, token budgeting, LangGraph, one provider, functional UI and reproducible evaluation; defer optional polish/advanced contradiction logic if needed, explicitly report any approved requirement not completed. React is part of MVP, not an optional replacement with Streamlit.
