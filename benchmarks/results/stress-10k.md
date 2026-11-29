# Milestone 1C · Synthetic scalability benchmark

The held-out archive used three labeled cases and 24 distractors. Its progress entry explicitly excludes the 10,000-record stress test. The earlier development profile measured 1,000 synthetic rows. Repository history and benchmark archives contained no completed 10,000-record run for the implementation at `0f85c1f`.

## Reproduction

From the repository root, use the locked Python environment and the pinned MiniLM snapshot under `.local/models/minilm`.

```bash
source scripts/env.sh
stress_report=$(mktemp /tmp/contextforge-stress-report.XXXXXX.json)
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.run --suite stress-10k --offline > "$stress_report"
```

The saved run used an Intel Core i5-1334U and CPU MiniLM. The command runs all four scales sequentially and creates a fresh temporary SQLite database and Qdrant Local index at each scale. The seeded shipment corpus uses nested prefixes. Each scale has 20 seeded, single-intent shipment-ID queries with one labeled relevant record apiece. The 10,000-record scale retains the original benchmark's query sample. The [raw JSON](stress-10k.json) includes data hashes, package and model versions, per-query timings, ranked IDs and packed IDs before and after reopening.

- Ingestion throughput is bulk fixture and outbox insertion plus reconciliation, including batched MiniLM and Qdrant writes. Embedding time includes the first lazy encoder load at each scale and vector conversion. The fixture bypasses chat extraction, deduplication and per-item API overhead.
- Retrieval includes SQLite corpus reads, tokenization, BM25, query embedding, Qdrant search and ranking. Packing times the context optimizer with precomputed candidates, no history and a fixed 512-token budget, including prompt and trace construction. Latency percentiles use nearest rank over the initial 20 queries. At this sample size p99 is the observed maximum.
- Precision@10 divides hits by 10, and recall@10 divides by the single labeled record. A perfect result on this fixture is 100% recall and 10% precision. The distinctive ID and uniform short templates limit what the scores say about semantic recall.
- CPU usage is runner CPU time divided by elapsed scale time, expressed as a percentage of one core. It includes storage open, ingestion, queries, reopen and cleanup. Peak RSS is the cumulative process high-water mark at each scale. Persistent disk size is the SQLite data file plus Qdrant files measured after closing, excluding model weights and process memory.
- Reopen reconstructs both storage handles in the same process without reseeding or reconciling. It checks SQLite active IDs and versions, the Qdrant point count and an empty outbox, then compares all 20 ordered top-ten ID lists and packed ID lists. OS caches may remain warm. The raw rows record those latencies separately.
- This serial synthetic benchmark makes zero LLM calls. Live generation, concurrent load and general answer quality remain outside these measurements.

## Results

One sequential run completed in 103.34 s. Latency columns show p50 / p95 / p99 in milliseconds.

| Records | Ingest records/s | Ingestion embedding (s) | Retrieval (ms) | Recall / precision @10 | Context packing (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 15.8 | 6.29 | 14.20 / 15.14 / 15.52 | 100% / 10% | 0.49 / 0.72 / 0.93 |
| 1,000 | 220.5 | 4.31 | 38.93 / 48.96 / 271.48 | 100% / 10% | 0.57 / 0.61 / 0.98 |
| 5,000 | 235.5 | 20.15 | 150.13 / 186.58 / 207.11 | 100% / 10% | 0.61 / 0.89 / 0.92 |
| 10,000 | 215.9 | 43.92 | 325.08 / 550.89 / 589.99 | 100% / 10% | 0.64 / 1.02 / 1.53 |

| Records | CPU s / avg one-core utilization | Peak RSS so far (MiB) | SQLite / Qdrant / total (MiB) | Reopen (ms) | Matching queries |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 8.24 / 116% | 688.8 | 0.16 / 0.41 / 0.57 | 15.39 | 20/20 |
| 1,000 | 12.57 / 192% | 776.6 | 0.57 / 4.00 / 4.58 | 57.31 | 20/20 |
| 5,000 | 55.43 / 195% | 902.6 | 2.48 / 20.01 / 22.49 | 272.68 | 20/20 |
| 10,000 | 113.21 / 185% | 964.4 | 4.84 / 39.98 / 44.82 | 618.15 | 20/20 |

All record and vector counts matched after reopening, with zero pending jobs at every size. The 10,000-record first query took 303.98 ms before reopening and 438.43 ms afterward. The reopened first query includes lazy encoder loading. The initial first query follows ingestion with an already loaded encoder.

## Bottlenecks and follow-up

- At 10,000 records, median query embedding took 11.64 ms, the rest of the dense path took 137.75 ms, and work outside the dense path took 170.03 ms. These are medians of per-query spans. At 1,000 records the corresponding medians were 9.75, 13.70 and 15.51 ms. The retrieval code reads and tokenizes the active workspace and rebuilds BM25 on every request. Profile those steps individually, then evaluate reusing the lexical corpus and BM25 index with workspace-scoped invalidation for inserts, updates and deletes.
- The Qdrant Local query span also grew with corpus size. Profile its filtering and similarity calculations separately and evaluate a server-backed index only if the remaining latency misses a defined workload target after lexical optimization. Qdrant files accounted for 39.98 MiB of the 44.82 MiB at 10,000 records.
- Embedding took 43.92 s of 46.14 s of reconciliation at 10,000 records. Measure encoder startup separately and compare batch sizes and thread counts before changing ingestion. The first scale includes the initial import and model load, which depresses its apparent throughput.
- Packing p95 stayed near 1 ms across this workload. Repeat the benchmark across several runs and query types before using tail latencies as capacity targets. The 1,000-record p99 was 271.48 ms even though p95 was 48.96 ms.
