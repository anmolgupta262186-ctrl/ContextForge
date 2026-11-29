# Held-out benchmark · 2026-11-30

Ran `python -m benchmarks.run --suite heldout` from code revision `23fe95b` after sourcing `scripts/env.sh`, with `HF_HUB_OFFLINE=1`, `CONTEXTFORGE_MODEL=llama3.2:3b` and Ollama on loopback. The runner created and removed temporary SQLite and Qdrant storage. The [raw JSON](heldout.json) contains all 30 rows, generated answers, per-row counts and run provenance.

Dataset version 1, seed 37, SHA-256 `1d5588310498033028c9f891decfb34d82cf3f8a5236dd5a84052345d87129d4`. The run used three questions, each with one labeled relevant record, plus 24 seeded distractors. It used the pinned CPU MiniLM encoder and the same Ollama model digest, temperature 0, 8,192-token context and 256-token output cap throughout. The 512-token equal-budget cap applies to estimated additional context. The seed controls distractor generation.

| Mode | Strategy | Recall@10 | Precision@10 | Packed recall | Rubric correct | Estimated input mean | Provider input / output totals | Row latency p50 / p95 (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Natural | Full history | 100% | 10% | 100% | 3/3 | 3,361.3 | 2,504 / 30 | 23.258 / 27.028 |
| Natural | Sliding window | 0% | 0% | 0% | 0/3 | 1,067.3 | 716 / 177 | 7.496 / 12.029 |
| Natural | Semantic RAG | 100% | 10% | 100% | 3/3 | 2,578.3 | 1,697 / 30 | 15.102 / 17.070 |
| Natural | Standard hybrid RAG | 100% | 10% | 100% | 3/3 | 2,578.3 | 1,697 / 30 | 1.081 / 1.580 |
| Natural | ContextForge | 100% | 10% | 100% | 3/3 | 683.0 | 421 / 80 | 3.390 / 4.890 |
| Equal | Full history | — | — | — | 0 eligible | 3,361.3 | — | — |
| Equal | Sliding window | 0% | 0% | 0% | 0/3 | 1,067.3 | 716 / 178 | 10.864 / 11.801 |
| Equal | Semantic RAG | 100% | 10% | 100% | 2/3 | 1,101.7 | 702 / 93 | 5.071 / 10.863 |
| Equal | Standard hybrid RAG | 100% | 10% | 100% | 2/3 | 1,101.7 | 702 / 75 | 1.556 / 5.552 |
| Equal | ContextForge | 100% | 10% | 100% | 3/3 | 683.0 | 421 / 80 | 3.452 / 5.116 |

Each group had three attempted cases. The 27 eligible calls completed with zero provider errors and returned 9,576 input and 773 output tokens, 10,349 total. Estimates use UTF-8 bytes plus template allowances. Provider totals come from Ollama's `prompt_eval_count` and `eval_count`. Equal-budget full history exceeded the cap on all three cases (2,770 estimated context tokens each), so there is no equal-budget full-history answer comparison. The natural-budget ContextForge result used **83.19% fewer provider-reported input tokens** than full history across three pairs, with a **0 percentage-point** difference under the existing rubric. Semantic and hybrid each used 32.23% fewer input tokens. Sliding window used 71.41% fewer and scored 100 percentage points lower.

## Failed cases and answer review

- **Sliding window, both modes.** Missed Atlas ledger (DuckDB), preferred tea (rooibos) and Beacon review (Thursday). The four most recent records were distractors, so all three gold records were absent.
- **Semantic and standard hybrid RAG, equal mode.** Both missed the Beacon review weekday despite packing the gold record. Their answers said the evidence concerned shipments and did not supply Thursday.
- **ContextForge, both modes.** The substring rubric passed all three answers. The tea answer first denied recalling the preference, then supplied rooibos. The Beacon answer claimed it lacked a specific weekday, then cited Thursday with a qualification. The runner's support proxy counts any rubric pass with the gold record packed, so it also passes these answers.

## Latency, resources and limitations

- Run time was 224.163 s with 5.073 s runner CPU time and 660,696 KiB peak runner RSS. Index setup took 3.214 s including encoder load, and disposable database/index files occupied 213,586 bytes before cleanup.
- The standalone retrieval probe measured 7.682 ms on its first query, with p50 7.946 ms and p95 10.754 ms across three ContextForge queries. It ran after indexing with the encoder loaded. Strategy row latency covers prompt preparation and generation. The runner used a fixed serial order with shared Ollama warmup and possible prompt-cache effects. With three cases, each p95 is the maximum observed, and latency differences cannot isolate strategy overhead.
- The Ollama process sampler observed 0.34 CPU seconds and 33,280,000 bytes maximum sampled RSS for visible matching processes. These partial measurements do not establish model-runner CPU time or peak memory. A near-completion `ollama ps` check reported a 100% CPU runner with an 8,192-token context.
- Precision@10 always divides by ten, even when fewer candidates exist. Full-history and sliding-window recall@10 use their history order. Three single-fact questions and one labeled record per question limit what the scores establish about long-context performance, compound retrieval, conflict handling or faithfulness.
- Pre-labeled memories bypass extraction and the chat workflow. Extraction, retry overhead, electricity and hardware are outside the measured token and cost figures. Local Ollama had no metered API charge.
