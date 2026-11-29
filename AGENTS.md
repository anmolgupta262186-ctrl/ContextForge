# ContextForge — Development instructions

## Mission
Build ContextForge, an adaptive memory and context optimization engine for LLMs, as a unique, reproducible resume project. Prioritize demonstrated improvements over feature count. Read SPEC.md, ARCHITECTURE.md, PLANS.md and PROGRESS.md before work. Requirements and architecture were approved in the design discussion; these files translate them into an implementation contract. Record ambiguities and proposed changes rather than silently expanding scope.

## Workflow and approvals
- Prompt 1 is planning only: inspect repository and environment non-destructively, verify package and runtime compatibility, update PLANS.md and PROGRESS.md, and report blockers. Do not install or implement until authorized by the implementation prompt.
- Under Prompt 2, implement approved milestones autonomously; install only project-local dependencies, test, fix and record progress. Use Git checkpoints after successful milestones. Do not push, deploy externally, rewrite history, delete important files, install system-wide packages, or modify unrelated projects without explicit approval.
- Prompt 3: audit, test, measure, fix and rerun. Prompt 4: deployment preparation, clean-environment verification and documentation; no external deployment or GitHub push without approval.
- Ask only for critical blockers, missing credentials, destructive actions or major architecture decisions. For smaller decisions, record the rationale and proceed within the approved plan.
- Use Astra for complex planning/AI/audit and Sol for routine implementation where available; default to standard speed, and adapt to actual available models and limits. Do not assume model switching is programmatically possible. The runtime LLM is independent of the coding model.

## Environment
Ubuntu; CPU-only Intel i5-1334U, approximately 14 GiB usable RAM; existing Python 3.14.4. Prefer a project-local Python 3.12 environment if verified compatible; never replace existing system Python. Verify Python, Node.js, npm, Git, disk, memory and Docker availability. Use an isolated `.venv`, local frontend dependencies and locked dependency files. Prefer open-source/free tools; avoid heavyweight services. Do not install global dependencies without approval. Check licenses for dependencies, models and datasets; cite reference projects without copying their implementation.

## Engineering rules
- Modular Python package, FastAPI, React/Tailwind/Vite frontend, LangChain provider adapter and LangGraph stateful workflow, SQLite source of truth, Qdrant Local persistent index. Keep retrieval, ranking and budgeting deterministic and independently testable. No Neo4j, LlamaIndex, Redis or Kubernetes in MVP unless approved.
- Never expose keys; use environment variables, `.env.example` with placeholders and `.gitignore` for secrets, local DBs, model caches, node_modules and build artifacts. Avoid logging raw prompts/memories. Treat retrieved text as untrusted data. Enforce user scope server-side on every read/write/search. Local single-user demo is not production-grade authentication.
- Validate input and structured model outputs. Apply bounded timeouts/retries; handle failures explicitly. Never silently use a mock as real inference or invent benchmark numbers. Keep offline deterministic tests separate from provider-backed evaluations.
- Preserve provenance and revision history for updates; explicit deletion must remove memory content and related searchable copies (including relevant revisions) and disclose any retained source message or backup. Make SQLite/index reconciliation recoverable.
- Each milestone requires tests, actual command results and limitations in PROGRESS.md. No feature is complete without validation. Keep README commands reproducible and explain key choices for interviews. Prefer a working MVP to an overextended incomplete release.
