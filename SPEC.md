# ContextForge — Product specification

## Goal and scope
Adaptive Memory & Context Optimization Engine for Large Language Models. Tagline: Remember intelligently. Retrieve precisely. Reason efficiently. A developer-facing engine with a polished demo dashboard that retains useful memories across conversations, retrieves relevant information, and constructs a token-bounded prompt. Target a seven-day functional MVP on a CPU-only Ubuntu laptop. Commercialization, distributed production infrastructure and novelty claims are out of scope. Inspiration: https://github.com/samarth1412/LLM-Context-Optimization-Engine ; independently implement and credit relevant sources.

## MVP user journeys
1. Chat in an isolated local workspace; later ask a question requiring information from prior sessions, including after restart.
2. Inspect, manually add, edit and delete memories; see source, timestamps, type, importance and update history.
3. Inspect retrieved candidates, ranking components, selected/rejected memories and reasons, actual token accounting and budget.
4. Run reproducible benchmark comparisons and view metrics, limitations and run configuration.
5. Configure a supported runtime LLM and context budget without exposing credentials. Support at least one real provider; offline tests need no key. A missing provider must produce a clear setup error, not fabricated output.

## Functional requirements
- FR1 Persist conversations, messages and typed memories; scope data by authenticated/local trusted workspace identity. Separate episodic facts, preferences, project facts and other useful facts using simple configurable categories.
- FR2 Extract bounded, schema-validated memory candidates from user messages; do not infer unsupported facts or automatically treat assistant-generated text as user truth. Preserve provenance. Permit explicit user edits and deletion. Support deterministic extraction fixtures for tests.
- FR3 Detect exact/near duplicates using normalized text and similarity thresholds. For simple explicit updates to the same subject/attribute, supersede the old active value and retain revision provenance. Do not overwrite ambiguous conflicts; flag them for review. Respect deletion.
- FR4 CPU embeddings using all-MiniLM-L6-v2; persist Qdrant vectors keyed by memory ID; BM25 keyword retrieval over active, scoped memories. Combine with reciprocal rank fusion, then rank by relevance, importance, recency and capped frequency. Reject unrelated candidates before auxiliary weighting.
- FR5 Adapt a bounded memory-context budget to query complexity; reserve system/current-query/recent-turn/output overhead; select useful nonredundant memories without exceeding provider limits. Count tokens with the configured model tokenizer when available; visibly label estimates otherwise. Return selection reasons and component scores.
- FR6 Use LangGraph to orchestrate bounded conditional steps (extract, validate, reconcile, retrieve, optimize, generate, finalize). No unlimited agent loops or autonomous external tools required. LangChain provides model adapters and structured output where supported.
- FR7 REST endpoints for chat, memory CRUD, context inspection, benchmark runs/results and health. Validate inputs, isolate user/workspace data, use clear errors. Provide React + Tailwind dashboard: Playground, Memory Explorer, Context Inspector, Benchmarks, Settings. Use original connected-node geometric logo concept.
- FR8 Persist benchmark runs with configuration, dataset/version/seed, metrics, failure counts and measured overhead. Compare full history, sliding window, semantic RAG, standard hybrid RAG and ContextForge. Use same model, prompts, output limits and test questions as applicable; report when full history exceeds context limits rather than silently truncating it. Separate tuning from held-out tests. Evaluate both equal-budget and natural-budget comparisons where meaningful.

## Nonfunctional requirements
CPU-first; low memory usage, lazy model loading, reproducible setup and deterministic retrieval tests; one backend worker with Qdrant Local. Server-side authorization/scoping, validation, secrets management, safe prompt boundaries, bounded inputs/retries and no raw sensitive logs. The demo runs locally by default; no public-facing deployment or enterprise security claims. SQLite is authoritative; recover from index inconsistency. Maintain modular interfaces and documentation. Frontend should be responsive, accessible, and display loading/error/empty states without invented data.

## Success criteria (targets, not claims)
- Persistent memory and CRUD across restarts; deleted or superseded content does not appear in active retrieval.
- No cross-workspace leakage in automated tests. Token bounds respected by all optimization test cases. Selection trace corresponds to actual prompt context.
- Target >=60% input-context token reduction versus full history for designated long-context tests where baseline fits; report per-scenario and aggregate results. Target >=85% relevant-memory recall on labeled held-out benchmark at a declared K/budget; report precision and actual achieved values.
- Response correctness/faithfulness comparable to full history on same answerable cases: propose tolerance of at most 5 percentage points on rubric-scored accuracy, subject to sample size and explicit reporting; not a promise of statistical equivalence.
- Test 10,000 memory records with CPU resource and latency reporting. Separate synthetic retrieval stress tests from realistic provider-backed answer evaluations. Do not require 10,000 live LLM calls.
- Report end-to-end and retrieval latency, token usage, estimated costs including extraction/retries where available, contradiction handling and failure cases. Document pricing assumptions/date, estimates, and excluded costs.
- Critical unit, integration and UI workflow checks pass; reproducible installation instructions, demo screenshots, architecture diagram, resume bullets backed by actual evidence.

## Deferred features
Cross-agent sharing, GraphRAG/Neo4j, LlamaIndex external document indexing, Redis caching if benchmark-driven, advanced compression/contradiction reasoning, model routing, enterprise authentication, production multi-tenancy, Kubernetes, public deployment. Do not trade critical MVP tests for optional features.
