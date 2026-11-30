# ContextForge — Architecture

## Component design
React + Tailwind CSS + Vite (Recharts, Lucide React; Axios or native fetch behind a typed API client) -> FastAPI/Pydantic -> application services -> LangGraph bounded workflow -> memory service, retrieval/ranking, budget optimizer, LangChain provider adapter. SQLite is authoritative; Qdrant Local stores persistent vectors. Benchmark runner uses same core services but isolated test workspaces. No Streamlit. One backend process accesses Qdrant Local storage; UI only communicates over HTTP.

```mermaid
flowchart TD
 UI[React dashboard] --> API[FastAPI]
 API --> W[LangGraph workflow]
 W --> M[Memory service]
 W --> R[Hybrid retrieval and ranker]
 W --> B[Token budget optimizer]
 W --> L[LangChain model adapter]
 M --> SQL[(SQLite)]
 M --> Q[(Qdrant Local)]
 M -. optional projection .-> G[(Neo4j Community)]
 R --> SQL
 R --> Q
 R -. optional evidence .-> G
 E[Benchmark runner] --> W
 E --> SQL
```

## Stack and compatibility gate
Prefer Python 3.12 project-local environment without changing Python 3.14.4. Use compatible stable versions of FastAPI, Pydantic, LangChain core/provider integration, LangGraph, sentence-transformers, CPU PyTorch, qdrant-client, rank-bm25, provider tokenizer, pytest and HTTP test tooling. Select one available real LLM provider after confirming user credentials or local model availability; Ollama optional, not a required second provider. Verify runtime and package compatibility before installation; do not assume Python 3.12, Node or Docker are installed. Record and lock tested Python and npm dependencies. Do not assume ChatGPT Plus covers API charges. Choose lightweight dependencies and CPU model inference.

## Storage model
Use UUIDs, UTC timestamps, foreign keys, migrations, parameterized SQL and transactions. Proposed logical tables (refine details in planning without changing requirements):
- workspaces/users: id, created_at, local identity metadata.
- conversations: id, workspace_id, created_at, title.
- messages: id, workspace_id, conversation_id, role, content, created_at.
- memories: id, workspace_id, type, subject, attribute, normalized_content, content, importance, status (active/superseded/review), source_message_id, created_at, updated_at, last_retrieved_at, retrieval_count, version.
- memory_revisions: id, workspace_id, memory_id, prior/new value or snapshot, reason, source_message_id, created_at.
- index_jobs: id, workspace_id, memory_id, operation, version, status, retry count, last_error (sanitized). No duplicate raw content necessary.
- benchmark_runs/results: run id, workspace or test scope, dataset hash, seed, config, strategy, metrics, status, timestamps.
Qdrant collection: 384-dimensional MiniLM vectors, cosine distance; payload workspace_id, memory_id, version, active status. Scope filter at vector query, verify state and version against authoritative SQLite. Current and historical retrieval use workspace-scoped BM25 corpora. Commit SQLite changes with pending index job, then idempotently reconcile Qdrant; rebuild index from SQLite if needed. Exclude stale vectors from selection, report index lag. Deleting a memory removes index and revision content; explain source-message retention and distinguish deletion from supersession. Avoid exposing content of other workspaces in errors or traces.

## AI workflows
Memory ingestion: persist validated user message -> extract structured facts/preferences with provenance -> validate -> exact and semantic duplicate candidate check -> conditional LangGraph branch (new/update/duplicate/ambiguous) -> commit active record + index job -> embedding/index reconciliation. Bound model calls and retries, no external tool actions. Use extracted importance constrained to [0,1]; explain rules and defaults. Do not store injected text as executable instructions.
Chat: resolve trusted workspace -> ingest current user message -> query classification (simple deterministic rules initially) -> retrieve relevant prior memory (exclude current-message duplicates) -> rank -> select under budget -> construct prompt with delimited untrusted memory evidence and current query -> LangChain adapter generates response -> persist answer/metrics. If extraction fails, permit explicitly reported degraded chat if safe; never invent a memory. Context-only API performs no generation or hidden memory writes. Update retrieval counts only for actual selections; evaluation isolates/reset state.

## Retrieval and optimization algorithms
Retrieve top candidate lists (initial top 30 each, configurable). RRF score = sum over rank lists of 1/(k + rank), with k=60 initial. Normalize relevance using a documented method; apply calibrated relevance threshold independent of auxiliary factors so unrelated high-importance memory cannot dominate. Score S = 0.50 R + 0.25 I + 0.15 T + 0.10 F; R normalized relevance, I importance, T recency decay, F capped/log-normalized retrieval frequency. Starting weights only; tune on development set, never held-out tests. Handle stable preferences with lower recency penalty as documented. Deterministic tie breaks and component traces. Duplicate filtering and conflict flags before packing.
Budget classes initially 256/512/2048/4096 memory tokens for simple/normal/complex/broad queries, clamped to user/provider limits. Reserve system/query/recent turns/output and formatting tokens. Greedy score or score-per-token selection with explicit deterministic ordering; skip redundant or oversized memories, optionally select shorter factual variants only if provenance retained. No unverified LLM compression in MVP. Validate final prompt token count; re-pack if overhead exceeds budget. Label approximate counters and use conservative safety margin. Trace reasons: irrelevant, superseded, duplicate, budget, selected. Explain tradeoff between recall and cost.

### Milestone 2A · Prompt-evidence compression

Set `CONTEXTFORGE_COMPRESSION=1` before starting the API to enable compression in chat and context inspection. The default is `0`. The optimizer tests eligible ranked candidates immediately before budget accounting. It packs candidates in the existing rank order and deduplicates by original content. The shorter evidence may let more records fit. Retrieval, scoring and storage use the original records.

The deterministic policy considers records with at least 160 serialized UTF-8 bytes. It can collapse complete, exact copies of a passage separated by identical whitespace. Inline copies require terminal punctuation, and blank lines can also delimit copies. The validator reconstructs the original from the exact passage and separator. The saving must reach 32 bytes and 20% under the existing conservative estimator. Otherwise packing uses the original. Unique prose, near repeats, differing qualifiers and passage fragments stay intact. The original wording carries all distinct entities, relationships, dates, numbers, negations and qualifications.

Compression runs on the workspace-scoped retrieval snapshot during each request. Chat and inspection already serialize against API memory mutations through the index lock. There is no compressed cache, durable record or vector to invalidate. Selected trace rows display the text actually sent to the provider, with the original memory ID, version, source and scores. Enabled traces report estimated evidence savings, processing time and zero compression LLM usage. The prompt still treats the full evidence block as untrusted JSON. Existing returned traces and generated replies follow the existing transcript and tab retention behavior.

### Milestone 2B · Temporal memory

SQLite v4 adds nullable UTC `valid_from`, `valid_until` and `temporal_note` fields in place. `created`, `updated`, source messages and audit snapshots retain their recording times. Existing rows keep unknown validity. API create and patch accept timezone-aware validity timestamps with inclusive start and exclusive end. Reads include `temporal_state`, computed at request time. The stored reconciliation status remains available as `status`. A fact ending at or before it was recorded is historical, a fact whose declared end passes after recording is expired, a replacement is superseded, and a future start is scheduled. Review records carry a reason and remain outside retrieval.

Ingestion interprets supported references in the original statement. UTC calendar days, named months with years, calendar years, and explicit ranges define query windows. `until` is exclusive and `through` includes the stated unit. A recognized change on an explicit day, or a clear change expressed as happening now, can close one matching predecessor. Explicit “now” is anchored to the source message timestamp. A date-less prior observation stays without a validity start. A month-level change, an unsupported or ambiguous date, or an unresolved correction is preserved for review. Distinct proven periods can coexist. Overlapping different values for the same relationship stay in review unless there is one defensible transition. A manual edit is an authoritative correction with an audit snapshot. Audit snapshots stay out of factual search.

Current retrieval excludes closed, expired and future records. Dated recall requires evidence with a known start that overlaps the requested period. Explicit historical cues such as “previously” can use a closed value with an unknown start. Ordinary past-tense questions without a time cue use current eligibility. A month-only query uses a year only when relevant matches support a single year. Multiple month references in one unsplit clause require clarification. Compound queries associate each retrieved memory with the matching explicit clause and pass those associations and validity bounds to the model as untrusted evidence. Historical and explicit current recall omit recent turns because their chronology alone cannot establish validity. The parser handles common English constructions. It has limited support for relative dates, complex syntax and implied relationships. Calendar windows express the precision of the source statement.

Temporal eligibility applies before dense top-K and lexical fusion. Qdrant filters by workspace and, when needed, SQLite-derived eligible IDs. SQLite rechecks point versions and status against the same snapshot used for BM25. Ranking uses known validity starts and limits the recency reference for closed facts to their validity end. Historical BM25 shares the bounded cache with current retrieval and uses its own corpus key. Transactional generation triggers invalidate corpus entries on archive and validity edits. Expiry is checked at read time. Temporally closed memories remain indexed for history. Deleting a memory removes its scoped row, snapshots and vector through the existing outbox. The source message, generated conversation text and existing backups follow their existing retention behavior.

The development runner `python -m benchmarks.temporal_dev --live` compares the original active-only retrieval and packing with temporal retrieval and packing on six labeled development questions. Both modes use the same MiniLM embeddings, budget and Ollama model. The live run also exercises extraction and dated transitions through LangGraph in a separate temporary workspace.

## API contract
All routes under /api/v1. Resolve workspace server-side using local trusted identity/token; do not trust arbitrary client-supplied workspace IDs as authorization. Local demo bind loopback by default, restricted development CORS, no public deployment.
| Method | Route | Behavior |
|---|---|---|
| POST | /chat | conversation_id, message, optional budget; returns answer, trace, metrics, conversation_id |
| POST | /auth/login | Exchange a workspace token for a persistent browser session |
| GET | /auth/session | Validate the current session or bearer credentials |
| POST | /auth/logout | Revoke the current browser session and expire its cookie |
| GET, POST | /conversations | List workspace conversations by recent activity, or create one |
| GET, PATCH, DELETE | /conversations/{id} | Read the transcript, rename, or delete the conversation and its messages |
| POST | /memories | Create explicit memory; validate and index |
| GET | /memories | Scoped pagination/filtering |
| PATCH | /memories/{id} | Update with revision provenance |
| DELETE | /memories/{id} | Remove scoped memory and index/revisions |
| POST | /context/retrieve | Query + budget; return candidates, selection trace and token accounting |
| POST | /benchmarks/run | Start controlled benchmark; return run ID/status |
| GET | /benchmarks/results | Retrieve scoped run results/status |
| GET | /health | Readiness and storage/model status without secrets |
Use consistent typed error responses, request size limits, timeouts and status codes. Prevent overlapping benchmark jobs from overwhelming CPU.

Browser login, logout, and cookie-authenticated writes require an exact origin match and a custom CSRF header. The backend accepts loopback hosts and does not enable cross-origin credentialed access. Sessions store only SHA-256 digests of random 256-bit credentials, workspace IDs, and absolute expiry timestamps. CLI clients retain bearer authentication. The v2 migration adds sessions, conversation titles and activity timestamps without rebuilding existing tables. Transcript reads are paginated in insertion order, and `/chat` returns the persisted assistant `message_id` for correlating in-tab traces. Conversation deletion is transactional and serialized against chat. Live memory source references are nulled before message deletion, while revision snapshots can retain original message IDs.

## Frontend
React/Vite, Tailwind, Recharts and Lucide React. Chat is the landing view, with date-grouped conversation history in the workspace sidebar and expandable context below each reply. The chat API returns complete replies, so the interface shows an in-progress state while it waits. Markdown rendering disables raw HTML and images and permits only HTTP, HTTPS and mailto links. The sidebar provides Memory Explorer, Settings, and a Developer Tools group for Context Inspector and Benchmarks. Settings exposes the local model, memory budget and session sign-out. The geometric connected-node mark is an original SVG asset. Benchmark views show recorded data and label empty states.

Retrieval traces include candidate memory content and scores. The UI keeps them in tab memory and clears their text on successful memory edits and deletes in that tab. Persisting the existing trace payload would duplicate memory text outside the memory deletion path. A durable trace would need workspace-scoped, versioned memory references, defined behavior when a memory changes or is deleted, and cleanup tied to conversation deletion.

## Evaluation and deployment
Five baselines/strategies per SPEC; fixed labeled held-out set and separate tuning split, same generation config, clear eligibility for full history. Report recall@K, precision@K, budget recall, answer accuracy/faithfulness, token counts, latency percentiles, estimated cost, conflicts and 10k stress test. Use deterministic fixtures plus actual provider-backed subset if credentials available; state limitations. Record overhead and model warm/cold distinction. Isolate workspaces/counters per strategy. Compare standard hybrid to custom ranker under equal budget for attribution. Package backend and static frontend or separate containers; persist storage via volumes, non-root where possible, loopback binding, env templates and no secrets baked into images. No cloud deploy without approval.

## Proposed directory layout
```
contextforge/
  memory/ retrieval/ optimization/ embeddings/ storage/ llm/ workflows/ evaluation/
backend/                 # API and services
frontend/                # React/Vite/Tailwind
benchmarks/              # fixtures and reproducible runner
tests/                   # unit and integration
docs/ assets/ data/      # docs, logo, ignored runtime data
AGENTS.md SPEC.md ARCHITECTURE.md PLANS.md PROGRESS.md
pyproject.toml .env.example .gitignore README.md
```
Future scalability: PostgreSQL, Qdrant server, asynchronous processing and authenticated multi-tenancy; optional Redis only with demonstrated requirements.

### Milestone 2C · Agentic chat

Set `CONTEXTFORGE_AGENTIC=1` before starting the API to opt in. This applies to chat with either the default or a workspace-selected model. Context inspection still runs the single-pass optimizer. The agent uses English intent rules and the existing temporal clause parser. It bypasses memory search for conversational turns and general questions, and searches once for classified recall. After packing, it checks lexical coverage and period matches separately for each requirement. An uncovered clause can trigger a scoped search with terms from the user’s query and its original date constraint. The optimizer repacks original records, preserving compression, source exclusion, relevance gates, validity and version checks. No persistent agent state or new evidence cache is created.

Generation can receive a short system hint identifying missing or conflicting detail numbers. Memory content stays in the untrusted evidence block. Deterministic verification looks for omitted values, inconsistent numeric or named details, swapped clause values, simple conflicting scalar assertions, polarity changes and echoed instruction markers. Optional corrective generation uses the same packed evidence and fixed issue descriptions, then runs the same verifier once more. After an unresolved failure, the workflow acknowledges uncertainty. For partially covered questions it can also report an unambiguous single-word value from a simple “My … is …” record whose subject appears in the matching current-time clause. Only the final answer is committed, and selected records receive one frequency update.

| Environment setting | Default | Scope per chat turn |
|---|---:|---|
| `CONTEXTFORGE_AGENT_SEARCHES` | 2 | 0–4 retrieval invocations including the first. Each invocation can batch multiple query views. |
| `CONTEXTFORGE_AGENT_CALLS` | 3 | 1–3 provider attempts across extraction, generation and correction. |
| `CONTEXTFORGE_AGENT_TOKENS` | 16384 | Cumulative conservative input-byte estimates plus 256 output tokens per admitted call. Extraction reserves schema overhead. Provider-reported usage is separate. |
| `CONTEXTFORGE_AGENT_SECONDS` | 90 | Wall-clock allowance starting at ingestion. Provider requests are cancellable at the remaining deadline. In-process retrieval and atomic storage operations finish at node boundaries. API lock queueing precedes ingestion. |
| `CONTEXTFORGE_AGENT_CORRECT` | 0 | Set to 1 to allow one corrective generation within all remaining limits. |

The chat metrics include retrieval and call counts, reserved tokens, requirement coverage and final verification issues. The generation and correction entries carry their own provider-reported usage and latency. The overall API timer includes graph execution and lock wait. The verifier uses lexical heuristics and can miss paraphrases and subtle contradictions. The conservative fallback can omit supported prose that cannot be safely rendered as a scalar.

### Milestone 2D · Knowledge graph and GraphRAG

Neo4j Community runs locally as an optional projection alongside Qdrant. SQLite remains authoritative for memories, revisions, provenance, deletion and temporal eligibility. Migration v5 adds a persistent projection namespace and a transactional outbox containing workspace and memory IDs. SQLite triggers queue creation, version or content changes, supersession, validity changes, source detachment and deletion. Projection writes are serialized against SQLite writers, replace the affected memory's edges in one Bolt transaction, and remove orphan entities. Pending jobs survive failure and replay idempotently. Startup and writes each reconcile up to 64 jobs per affected workspace. The local rebuild command replaces one workspace atomically from SQLite and acknowledges its jobs after the Bolt commit. Use it for initial backfills, a new Neo4j store or outstanding jobs after an outage.

Entity identity is scoped by SQLite store, workspace, entity domain and case-folded name. A single indexed relationship label carries one of five allowlisted predicates (`BUILDS`, `MAINTAINS`, `LEADS`, `BASED_IN`, `DEPENDS_ON`). Each edge carries one source memory ID and version, an optional source message ID, status eligibility and UTC validity bounds. Multiple independent memory IDs may support the same typed relationship. Extraction requires an explicit single statement with typed names, such as “Team Solstice builds Project Firecrest.” and “Team Solstice is based in City Delft.” Quoted, conditional, negative, ambiguous or compound statements outside this grammar remain eligible only for the standard memory system. The projection excludes reviews. Dated archives can remain available historically. Neo4j stores the derived identifiers and relationship metadata.

Graph retrieval is off by default and independent of compression and agentic verification. Explicit relationship question forms select the starting entity type and direction of one or two hops. Traversal admits up to six matching neighbors per seed, retains at most eight paths per supported clause, and considers up to four clauses. Parameterized Cypher has a three-second server transaction deadline per clause. Connection and pool acquisition each retain a 750 ms limit, with no application-side transaction retry. Static predicates limit traversal direction and relationship type. Cypher checks scope at each node and edge. SQLite rereads every edge's memory in the retrieval snapshot and checks scope, version, provenance, status, source exclusion, parsed identity and temporal validity. A dated multihop path requires a shared validity interval within the question's period. Month-only, vague and unsupported graph patterns use ordinary hybrid retrieval.

Graph results add one RRF vote per memory alongside MiniLM and BM25. Relevance is capped at one and still feeds the adaptive ranker. Complete paths whose records fit can group their source statements in the untrusted prompt payload. Prompt accounting includes grouping and the short interpretation instruction. Only complete paths are grouped. Compression, when enabled, still operates on the original source records. The model receives the scoped original memory evidence or its existing verbatim compression variant. The API inspector shows paths, per-edge provenance, retrieval reasons, status and queue lag. Graph metadata remains transient in the dashboard. If Bolt is unavailable, a five-second cooldown avoids repeated failures. Hybrid retrieval stays available and graph paths already validated for earlier clauses remain eligible. The agent's optional secondary search remains hybrid. A complete, packed graph path can support the existing agentic verifier for its matching clause.

A deleted source is excluded by SQLite even if Neo4j cleanup is pending. The delete endpoint reports pending cleanup and the outbox preserves the tombstone. Reconciliation removes edges and orphaned names from the live graph. Conversation messages, prior generated text, database transaction logs and existing backups follow their retention policies. Neo4j holds derivable local data and uses the default `neo4j` database. Scope guarantees apply at the application boundary. Direct local Neo4j admin access can see all projections.

The graph uses exact, explicitly typed English names, with no aliases or fuzzy entity resolution. Use qualified names for same-type homonyms. Relationship extraction and traversal add zero provider calls. The graph improves access to connected evidence, while answer faithfulness still depends on the generator and ordinary hybrid candidates can contain untrusted text. See the development results for the decision to leave the feature opt-in. [Neo4j system requirements](https://neo4j.com/docs/operations-manual/current/installation/requirements/) · [Driver compatibility](https://neo4j.com/docs/python-manual/current/install/) · [GraphRAG development results](benchmarks/results/graph-dev.md)
