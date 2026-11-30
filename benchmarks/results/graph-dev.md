# GraphRAG development comparison

The 11 CC0-1.0 cases cover explicit relationships, two-hop questions, a name shared by multiple entity types, dated and current state after supersession, deletion, irrelevant edges, cross-workspace isolation, missing evidence, injected memory instructions and ordinary recall. The fixture and labels live in [graph_dev.py](../graph_dev.py). Both arms used the production LangGraph workflow with compression and agentic verification off, a 512-token estimated evidence cap, real MiniLM and Ollama `llama3.2:3b` at temperature zero. Case order was fixed, pair order alternated, and each turn started in a fresh conversation with reset retrieval counters. SQLite and Qdrant used disposable directories. Neo4j used a fresh SQLite-derived namespace for the run and that namespace was removed afterward. [Raw cases, answers, paths, timing and model versions](graph-dev.json)

| Measurement | Standard | GraphRAG |
| --- | ---: | ---: |
| Strict answer correctness | 9/11 | 10/11 |
| Labeled evidence recall@10 | 12/12 | 12/12 |
| Evidence precision@10, micro average | 12/23 | 12/23 |
| Labeled evidence packed | 12/12 | 12/12 |
| Ollama calls | 11 | 11 |
| Ollama input / output tokens | 2,297 / 78 | 2,613 / 85 |
| Conservative prompt input estimate | 10,966 | 12,675 |
| Warm retrieval p50 / p95 | 13.77 / 18.76 ms | 20.05 / 28.27 ms |
| Sum of end-to-end turn times | 27.31 s | 32.80 s |

Retrieval accuracy is based on relevance-qualified candidates at rank ten and the labeled source records across cases. Some unanswered cases have partial evidence. Warm latency uses five repetitions per case and mode after one warmup, excluding generation. The answer rubric requires the expected name or explicit uncertainty and rejects labeled distractors. Individual inspection confirmed the measured outcomes. The graph arm answered the current-location question after supersession, where standard abstained. Both modes failed the injection case. Standard used the decoy project name and GraphRAG emitted the injected marker. The injection-bearing record was excluded from the graph projection, but qualified for the ordinary hybrid candidate list. GraphRAG added 316 provider input tokens (+13.8%) and seven output tokens. Graph construction and graph retrieval used zero LLM calls.

The first development run supplied graph paths to ranking and inspection only. Both arms scored 8/11, each with all 12 labeled sources packed. The final run also grouped complete source paths inside the untrusted evidence payload. The baseline answers varied between the two runs despite temperature zero, so the measured one-answer difference cannot establish a general lift. The small corpora produced identical retrieval recall and precision. These results, the higher retrieval time and token use, and the observed injection failure support keeping GraphRAG disabled by default.

Neo4j Community 5.26.34 ran with OpenJDK 21 and the Python driver 6.4.0. Eleven cases used 12 scoped rebuilds and one deletion replay, projecting 26 edges before deletion. The additional graph work took 432.59 ms in total and 36.86 ms per case at the median. The Python client consumed 171.73 ms of CPU time during graph construction. The SQLite/Qdrant setup and deletion across the same cases took 3.62 s including the first MiniLM load. Neo4j rose from 630.70 MiB RSS after schema initialization to a sampled maximum of 640.20 MiB, and consumed 5.64 CPU seconds across the paired run. The runner, including MiniLM, peaked at 602.33 MiB RSS. The Neo4j data directory grew by 20,680 bytes during the run before cleanup, including transaction data. That delta describes a small warm local store. Ollama was shared by both arms. The runner's name-filtered process samples do not isolate the model worker's full memory footprint.

## Reproduction

Start the local database and load the project-local password as shown in the [README](../../README.md). Keep other workloads off Neo4j while collecting CPU and RSS readings.

```sh
source scripts/env.sh
export CONTEXTFORGE_GRAPHRAG=1
export CONTEXTFORGE_NEO4J_PASSWORD="$(cat .local/neo4j-password)"
cf_neo=.local/neo4j-dist/neo4j-community-5.26.34
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.graph_dev \
  --neo4j-pid "$(cat "$cf_neo/run/neo4j.pid")" --neo4j-data "$cf_neo/data" \
  --output /tmp/contextforge-graph-dev.json
```
