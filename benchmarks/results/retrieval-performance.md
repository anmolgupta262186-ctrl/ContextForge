# Retrieval performance · workspace BM25 cache

Run from the repository root with the locked project environment, the pinned MiniLM model already cached, and baseline commit `91924fb` available locally.

```sh
source scripts/env.sh
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.retrieval_performance \
  --output /tmp/contextforge-retrieval-performance.json
```

The runner uses the archived stress fixture's seed, shipment corpus generator and 20 query IDs at each size. The original and current retrieval functions alternate order on each pair and share the same disposable SQLite database, Qdrant collection, CPU encoder and fixed ranking clock. The model and vector store are warm for both, and the optimized warm measurement starts after one cache-building call. Ranking and packing are checked separately from the uninstrumented retrieval timer. Both profiler passes run after the paired timing loop. No live generation is involved. [Raw results](retrieval-performance.json)

## Implementation

A SQLite migration installs workspace generation counters maintained by triggers in the same transaction as changes to the active lexical corpus. Retrieval reads the generation, builds or reuses the lexical index, and fetches current candidate metadata within one WAL read snapshot. Searches validate dense candidates against SQLite status, workspace and version. Cache entries are keyed by database instance, workspace and lexical strategy. A lock protects the four-entry LRU and snapshot selection. Queries that exclude an active record from the current source build a filtered corpus for that call so document frequencies remain exact. Ranking-only metadata, such as retrieval frequency, is read fresh without rebuilding BM25.

Warm retrieval avoids loading every memory row into Python, re-tokenizing each document and rebuilding BM25. It keeps exact top-30 ordering with a bounded heap and still evaluates the original BM25 and fusion rules. The cache shares repeated token strings within each corpus and retains no raw memory text. A committed corpus mutation invalidates the generation immediately. Storage for the old in-process entry is reclaimed on a later lookup or eviction once active readers release it.

## Results

| Active memories | Before p50 / p95 | Warm cache p50 / p95 | p50 reduction | First query with empty cache | Retained cache per strategy |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 27.27 / 46.22 ms | 16.77 / 26.75 ms | 38.5% | 26.81 ms | 0.52 MiB |
| 10,000 | 188.39 / 204.43 ms | 100.22 / 106.07 ms | 46.8% | 166.95 ms | 4.70 MiB |

All 40 pairs returned identical ranked candidate IDs and packed IDs. Both paths recovered all 40 labeled targets in the top ten. At 10,000 records, the five-query CPU profiler pass attributed 197.63 ms to baseline full-row reads and 145.65 ms to BM25 construction. The warm implementation called neither path. BM25 scoring still took 39.38 ms over those five warm calls.

A separate five-query timing pass measured Qdrant Local search at 7.48 ms per query at 1,000 records and 77.40 ms at 10,000. Workspace payload masking accounted for 6.24 ms and 67.02 ms respectively, and cosine scoring accounted for 0.80 ms and 9.70 ms. Qdrant Local computes scores across the collection and applies a Python payload filter. The production path retains that workspace filter and Qdrant's existing scoring, limit and tie behavior. At 10,000 records the measured filter consumed about 87% of Local search time, making it the largest remaining cost.

Memory figures are retained Python allocations for one ContextForge entry, measured with `tracemalloc` after filling and clearing the cache. They exclude allocator overhead, native process RSS, transient rebuild memory and additional cached workspaces or strategy variants. The four-entry bound is by entry count. This serial benchmark uses one workspace and short synthetic queries, with no distribution of write frequency or concurrent load. The cache benefit applies to repeated reads of a stable corpus. Corpus writes and source exclusions can require rebuilding. Reported latency includes MiniLM and SQL but excludes packing, index reconciliation and provider work.
