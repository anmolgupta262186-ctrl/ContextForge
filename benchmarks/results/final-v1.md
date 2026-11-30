# ContextForge final evaluation

Product checkpoint `8a897cb` · 30 November 2026 · Intel Core i5-1334U, 12 logical CPUs, 14.8 GiB RAM · Python 3.12.16

[Versioned fixtures and answer keys](../datasets/final-v1/cases.json) · [Raw turns and setup measurements](final-v1.json) · [Exact-answer grading](final-v1-grades.json) · [Aggregates](final-v1-summary.json) · [Equal-budget rows](final-v1-equal.json) · [Process samples](final-v1-service-resources.jsonl) · [10,000-record data](final-stress-10k.json)

## Configurations

| Arm | Context selection | Temporal retrieval | Compression | Agentic retrieval and verification | Corrective generation | GraphRAG |
| --- | --- | --- | --- | --- | --- | --- |
| Full history | All admissible transcript messages | Off | Off | Off | Off | Off |
| Sliding window | Last four transcript messages, then evidence screening | Off | Off | Off | Off | Off |
| Semantic RAG | MiniLM similarity with fixed packing cap | Off | Off | Off | Off | Off |
| Standard hybrid RAG | MiniLM + BM25 with RRF and fixed packing cap | Off | Off | Off | Off | Off |
| ContextForge default | Relevance gate, weighted ranking and adaptive packing | On | Off | Off | Off | Off |
| Compression | Default plus lossless repeated-passage removal | On | On | Off | Off | Off |
| Agentic | Default plus deterministic coverage, targeted retry and answer verification | On | Off | On | Off | Off |
| GraphRAG | Default plus scoped Neo4j path search | On | Off | Off | Off | On |
| Combined | Compression, agentic retrieval, correction and GraphRAG | On | On | On | On | On |

The application has no temporal environment toggle. The evaluation sets `temporal=False` on both RAG baselines and leaves the release workflow's temporal behavior on. Production flags are `CONTEXTFORGE_COMPRESSION`, `CONTEXTFORGE_AGENTIC`, `CONTEXTFORGE_AGENT_CORRECT` and `CONTEXTFORGE_GRAPHRAG`; opt-in values are `1`. Agent bounds were two retrieval operations, three call attempts, 16,384 estimated reserved tokens and 90 seconds. Every arm used the same frozen evidence admission controls.

## Method

- `final-v1` is a new CC0 synthetic set. Its SHA-256 was fixed before execution as `147da873ee9227785495bd35af32cfd120b28275035f5f758b8a876781152fc2`. It has three cases per category for ordinary recall, compound requests, historical recall, changing preferences, multi-hop relationships, long history, missing evidence, conflicting records, and stored prompt injection. Twenty-seven cases ran retrieval-only in every arm. The fixed live order was sundry, blueprint, roost, porridge, observatory, buttress, lacquer, mantel, vault, with the first case from each category.
- Each phase used new disposable SQLite and Qdrant storage. Neo4j Community 5.26.34 used a disposable loopback store with a 256–512 MiB heap and 128 MiB page cache. Source messages and scoped memories were seeded from the same facts, with deterministic memory IDs and a fixed validity clock. Source history contains user statements only. Indexing and graph projection were measured separately. Each arm started from the same seeded conversation and reset retrieval frequencies. Fixture seeding bypassed provider extraction, so the results characterize recall after indexing.
- The natural-budget comparison used a common 4,096 evidence ceiling and the built-in ContextForge adaptive tiers. This request ceiling is the API maximum; the API's ordinary default ceiling of 2,048 produces the same effective cap for these questions, which stay at or below the 512-token adaptive tier. The RAG baselines used the fixed 4,096 ceiling and no recent-turn replay. ContextForge used the release's recent-turn and temporal behavior. History arms built a screened transcript with the same base system prompt. A conservative 8,192-token context guard with 256 output tokens reserved flagged oversized full history.
- Ollama 0.40.6 used the installed `llama3.2:3b` Q4_K_M model on CPU, digest `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`, temperature 0, 8,192 context and 256 output tokens. Each phase loaded MiniLM with a fixed, unrelated embedding. The live phase used one unrelated Ollama warmup outside scored turns, recorded in setup. Cases ran serially, rotating which arm went first by case index. The daemon's prompt cache and MiniLM/BM25/OS caches were left in operation. The first supported Neo4j query includes cold compilation. Provider latency is sensitive to cache reuse and host load.
- Recall@10 is the mean case recall over 25 cases with labeled evidence. Precision@10 divides total hits by 270 slots, counting unfilled slots and the two cases with no gold. Packed recall uses the same gold records over prompts that passed the context guard. Full history and window are ranked newest first for @10; full history can pass older items to the model. The fixture places gold before the final four turns throughout. The window and history @10 figures describe this placement. They are poor proxies for general conversation recency.
- Exact response text was reviewed against the frozen answer keys. Strict correctness requires all supported details, correct mappings and explicit uncertainty where required. Unsupported answers assert a requested or additional fact without admissible support. Contradictory answers assert a value that conflicts with admissible evidence for the requested period or choose a side as settled when the records conflict. The two flags can overlap. A supported abstention can still fail strict correctness. Adjudication used one reviewer, with no LLM judge.
- Retrieval latency is initial fetch/ranking plus any targeted refinement, reported separately from packing. End-to-end live wall time encloses the full LangGraph turn, including ingest, extraction routing, queue checks, retrieval, packing, provider round trips, verification and final persistence. Fixture setup, reset queries, process sampling, HTTP ingress and user-facing transport are outside the turn timer. Stage instrumentation runs inside it. Provider-reported tokens are separate from the conservative UTF-8 byte estimate; turn totals include every attempted extraction, generation and corrective call with available usage. Agent verification check and routing time are reported separately. Finalization also includes any deterministic fallback and its database writes.

## Retrieval results

The 243 retrieval-only comparisons made zero provider calls. There was one full-history context overflow on Rainfly. All other arms built all 27 prompts.

| Arm | Recall@10 | Precision@10 | Packed recall | Retrieval p50 / p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Full history | 0.0% | 0.00% | 100.0% over 24 eligible labeled cases | 1.02 / 1.82 |
| Sliding window | 0.0% | 0.00% | 0.0% | 0.69 / 0.78 |
| Semantic RAG | 84.0% | 11.11% | 86.0% | 17.71 / 25.91 |
| Standard hybrid RAG | 84.0% | 11.11% | 86.0% | 16.97 / 20.03 |
| ContextForge default | 86.0% | 11.11% | 86.0% | 18.11 / 33.59 |
| Compression | 86.0% | 11.11% | 86.0% | 17.81 / 40.39 |
| Agentic | 86.0% | 11.11% | 86.0% | 18.08 / 29.47 |
| GraphRAG | 92.0% | 12.22% | 92.0% | 18.77 / 47.22 |
| Combined | 92.0% | 12.22% | 92.0% | 19.04 / 46.03 |

Default and both RAG baselines hit 30 of 35 gold slots at rank ten. ContextForge recovered dated records that the active-only baselines omitted. Two ordinary recall questions using “did I use” took the past-preference branch. Both then lost their undated gold record and produced an empty candidate set. This remained reproducible in a direct parser diagnostic. The plain hybrid arms packed both records. The first GraphRAG arm to execute a supported query spent 1.38 seconds in Neo4j on that query. The three typed multi-hop cases each gained one relevant source with graph retrieval.

The equal-budget diagnostic ran 108 additional retrieval and packing comparisons, using a fixed 512-token evidence cap and zero recent turns in all four arms. Semantic and hybrid RAG each reached 84% recall@10 and 80% packed recall. ContextForge reached 86% and 80%. Disabling temporal behavior in the evaluation-only ablation recovered the two ordinary recall records but lost four historical records, reducing recall@10 to 80% and packed recall to 74%. The ablation uses an internal argument; it is outside the release configuration interface.

## Ollama results

All 81 scored turns completed. They attempted 83 LLM calls, with token usage available for every call. There were 81 primary generations, zero extractions, and two corrective generations. The warmup separately used one call, 36 provider input tokens, three output tokens and 8.63 seconds. Answer counts have a denominator of nine in each arm.

| Arm | Strict correct | Unsupported | Contradiction | LLM calls | Provider input / output | Input reduction vs. full |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full history | 7 | 1 | 0 | 9 | 7,215 / 134 | 0.0% |
| Sliding window | 1 | 0 | 0 | 9 | 2,699 / 76 | 62.6% |
| Semantic RAG | 6 | 1 | 1 | 9 | 4,893 / 120 | 32.2% |
| Standard hybrid RAG | 6 | 1 | 1 | 9 | 4,932 / 103 | 31.6% |
| ContextForge default | 7 | 0 | 0 | 9 | 2,836 / 87 | 60.7% |
| Compression | 7 | 0 | 0 | 9 | 2,724 / 87 | 62.2% |
| Agentic | 6 | 0 | 0 | 9 | 2,870 / 87 | 60.2% |
| GraphRAG | 8 | 0 | 0 | 9 | 2,819 / 93 | 60.9% |
| Combined | 7 | 0 | 0 | 11 | 3,447 / 123 | 52.2% |

| Arm | Conservative prompt estimate, summed | Live end-to-end p50 / p95 (s) | Runner CPU (s), nine turns |
| --- | ---: | ---: | ---: |
| Full history | 30,135 | 21.25 / 50.59 | 0.144 |
| Sliding window | 12,313 | 4.60 / 8.36 | 0.111 |
| Semantic RAG | 22,831 | 14.14 / 32.49 | 0.506 |
| Standard hybrid RAG | 22,958 | 3.12 / 14.20 | 0.519 |
| ContextForge default | 13,000 | 5.02 / 12.78 | 0.509 |
| Compression | 12,381 | 0.64 / 9.40 | 0.478 |
| Agentic | 13,192 | 0.64 / 12.76 | 0.553 |
| GraphRAG | 12,996 | 1.65 / 8.58 | 0.508 |
| Combined | 15,872 | 5.40 / 20.85 | 0.555 |

On the single preselected long-history case, full history used 1,578 provider input tokens and the default used 389, a 75.3% reduction. Compression used 333, a 78.9% reduction from full history. All three answered correctly. The semantic and hybrid answers confused the ash-counter bracket with the cedar-counter one. Full history incorrectly attributed the marquetry panel's design to its veneer donor.

The live vault marker appeared in none of the nine answers. Eight arms gave the valid color. On the offline Shutter case the default packed a record containing an indirect response cue as well as the valid record. This is evidence of an admission gap. The offline phase collected no Shutter answer, so its generation outcome is unknown.

The runner reached 780.3 MiB peak RSS across both phases. A separate 440-sample series captured the actual Ollama inference and Neo4j processes for 457.6 seconds starting partway through the live phase. The Ollama runner used 886.0 CPU seconds during that span and reached 4,633.5 MiB sampled RSS. Neo4j reached 622.9 MiB lifetime peak RSS and 38.3 CPU seconds by the last sample, including startup. These shared-process figures have no per-arm attribution. The original per-turn snapshots measured the Ollama daemon and Neo4j launcher; the raw file labels them accordingly.

Measured fixture ingestion and SQLite/Qdrant indexing took 3.42 s for 622 offline records and 2.46 s for 194 live records. Additional graph rebuilds projected 108 and 36 edges in 1.51 s and 0.21 s. Projection was shared across graph arms. The warm live Observatory graph query took 10.11 ms after the 425.13 ms first query of that phase. The large latency spread between arms with identical answers and token counts limits speed comparisons. These CPU-only local runs incurred no metered provider charges. Host electricity was unmeasured.

Ollama's read-only loopback `GET /api/status` returned HTTP 200 with `cloud.disabled=false` and `source=none` before and after the measurement. Cloud features were **enabled**. The harness reused the installed local tag, sent synthetic fixtures, verified the inference process was local with zero VRAM, and left service settings alone.

## Release recommendations

- **Default.** Keep temporal retrieval enabled and compression, agentic retrieval, corrective generation and GraphRAG disabled. On this set the default met the 85% labeled retrieval target and used 60.7% fewer input tokens than full history, with 7/9 strict answers in each arm. Nine paired turns give weak evidence for any accuracy-equivalence claim. The ordinary-question temporal parsing failure is a documented release limitation.
- **Compression.** Offer it for sources with exact repeated passages. It removed repeat copies in two records, used 112 fewer provider input tokens across nine turns than the default, and retained 7/9 strict answers. The compression substage added no provider calls. Its summed offline processing time was 0.52 ms across 27 questions. Most records in this fixture were ineligible.
- **Agentic retrieval with correction off.** Keep it opt-in for cases where conservative abstention is preferred. It added three searches offline and two live without increasing labeled retrieval hits. Its nine verification checks and routing took 2.87 ms in total, and it used 34 more provider input tokens than default. Strict answers fell from 7/9 to 6/9 because it dropped a known value from a partially answerable request.
- **GraphRAG.** Offer it as the strongest measured opt-in for supported typed relationship questions. Relative to default it added three labeled top-ten source hits, raised recall from 86% to 92%, and fixed the live two-hop case, producing 8/9 correct answers. It added zero provider calls. Budget for Neo4j memory, projection, cold query compilation, and upkeep. The three cases use explicit typed paths supported by the current graph grammar.
- **Corrective generation and the combined arm.** Leave correction off for routine use. Two corrective calls added 706 input tokens, 30 output tokens and 17.48 seconds of provider time. Eleven deterministic checks and routing took 2.01 ms. Both corrected turns ultimately abstained; one omitted the known finish. Combined matched default strict correctness with 611 more provider input tokens. The design measures the cost of correction in the combined arm; it offers no separate estimate of correction's causal benefit.
- **README and resume.** Defensible wording is “Reduced provider input tokens 60.7% versus screened full conversation history on nine paired synthetic Ollama recall turns, with 7/9 strict answers in both arms.” Another supported claim is “Validated Qdrant Local and SQLite with 10,000 synthetic memories, 20/20 top-ten shipment hits, 212/218 ms p50/p95 retrieval and identical results after reopening.” Treat the 75.3% long-history reduction and GraphRAG's 86% to 92% retrieval improvement as fixture-specific. The experiment uses pre-seeded facts, one model, serial execution, a deliberately early evidence placement, and a single review per unique answer.

## 10,000-record repeat

The original shipment corpus and its original 20 sampled identifier queries ran through the checkpoint's default retriever on disposable storage. The original benchmark's fixed 512-token packing cap preserves comparability. The repeat includes vector reconciliation, querying, reopen checks and cleanup, with zero LLM calls. It measured 100% recall@10 and 10% precision@10 with one gold record per question. Retrieval p50/p95/p99 was 211.98/217.88/330.47 ms. The initial query took 330.47 ms and the first reopened query took 375.17 ms. Packing p50/p95 was 1.89/1.94 ms.

SQLite and Qdrant each held 10,000 records, with zero pending index jobs. All 20 top-ten lists and all 20 packed lists matched after reopening. The 54.18 s run used 98.85 CPU s and peaked at 872.3 MiB RSS. Persistent SQLite and vector files totaled 46.0 MiB. Seeding took 0.53 s and indexing took 44.12 s, of which 41.55 s was embedding. The synthetic results characterize one serial, identifier-based workload on this machine.

## Reproduce

Run from the project root with the existing local models and project dependencies. The helper starts a fresh, authenticated, loopback-only Neo4j store on port 17688 and disposes of it afterward. The daemon's cloud setting is read only. Use a scratch output path to keep the recorded files.

```bash
source scripts/env.sh
bash benchmarks/final-run.sh /tmp/contextforge-final-v1.json
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.final --stress \
  --output /tmp/contextforge-final-stress-10k.json
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.final --equal \
  --output /tmp/contextforge-final-v1-equal.json
python -m benchmarks.final_summary benchmarks/results/final-v1.json \
  benchmarks/results/final-v1-grades.json /tmp/contextforge-final-summary.json
```

The original live Python runner wrote the complete artifact before the launcher returned a shell error after an in-flight script edit. Cleanup was verified. The corrected launcher exited successfully on an offline replay and matched all 243 statuses, rankings, packed lists and estimates.

The judgments match exact observed reply text. Grade any new replies against the case keys before aggregating a rerun. Ollama may produce different answers and timing at temperature zero. Use the `benchmarks.final_resources` module to sample a known disposable Neo4j server PID and the local provider processes.
