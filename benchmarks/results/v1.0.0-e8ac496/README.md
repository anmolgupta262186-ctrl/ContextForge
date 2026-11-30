# ContextForge v1.0 live validation

Evaluated source `e8ac496161a0cdb44e23633b4cc60a1a41aed435` with clean tracked benchmark and product files on 30 November 2026.

[Raw matrix](raw.json) · [Exact-answer grades](grades.json) · [Aggregates](summary.json) · [Frozen fixtures](../../datasets/final-v1/cases.json) · [Archived methodology and results](../final-v1.md)

## Method

- Ran the existing natural-budget matrix against `final-v1`, SHA-256 `147da873ee9227785495bd35af32cfd120b28275035f5f758b8a876781152fc2`. Nine arms each ran 27 retrieval-only cases and the same nine preselected live cases, one per category. The runner rotated arm order by case. The default arm used temporal retrieval with compression, agentic retrieval, correction and GraphRAG off.
- Used disposable SQLite, Qdrant Local and authenticated loopback Neo4j Community 5.26.34 with pre-seeded synthetic evidence. Used local Ollama 0.40.6 with `llama3.2:3b` on the Intel Core i5-1334U CPU, model digest `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`, temperature 0, an 8,192-token context and a 256-token output cap. The raw report records the pinned MiniLM revision. The existing local Ollama daemon reported cloud features enabled. The run used the installed local model.
- Macro recall@10 averages the fraction of labeled records retrieved per case over 25 cases with gold evidence. Packed recall counts those records in the generated prompt, over eligible cases. The history ranking measures the most recent ten messages. Screened full history can send older evidence to the model. The fixture puts gold before the last four messages. One offline full-history case exceeded the context guard.
- A single reviewer checked each distinct observed answer against its frozen key, using the archived judgment for byte-identical replies with the same case. Strict correctness requires all requested supported facts, proper assignment, and explicit uncertainty where the key requires it. An unsupported assertion can also be contradictory. On the partial-evidence case, abstaining from both parts fails the rubric.
- Ollama-reported input and output totals cover every scored provider attempt. One unrelated warmup is recorded separately in the raw setup data. Pre-seeding excludes extraction from the measured workload. End-to-end wall time covers the instrumented LangGraph turn through persistence, excluding fixture setup, HTTP ingress and transport. Latency uses the runner's nearest-rank percentiles, so p95 is the maximum of nine live turns per arm.

## Results

| Arm | Macro recall@10 | Packed recall | Strict correct | Unsupported / contradictory | LLM calls | Ollama input / output tokens | Input savings vs. full history | End-to-end p50 / p95 (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Screened full history | 0.0% | 100.0% (24 cases) | 7/9 | 1 / 1 | 9 | 7,215 / 126 | 0.0% | 17.89 / 46.24 |
| Sliding window | 0.0% | 0.0% | 1/9 | 0 / 0 | 9 | 2,699 / 83 | 62.6% | 4.51 / 7.22 |
| Semantic RAG | 84.0% | 86.0% | 6/9 | 2 / 1 | 9 | 4,893 / 108 | 32.2% | 12.24 / 21.34 |
| Standard hybrid RAG | 84.0% | 86.0% | 6/9 | 1 / 1 | 9 | 4,932 / 103 | 31.6% | 2.70 / 13.69 |
| ContextForge default | 94.0% | 94.0% | 8/9 | 0 / 0 | 9 | 3,014 / 90 | 58.2% | 5.18 / 10.20 |
| Compression | 94.0% | 94.0% | 8/9 | 0 / 0 | 9 | 2,902 / 90 | 59.8% | 0.69 / 7.46 |
| Agentic | 94.0% | 94.0% | 6/9 | 0 / 0 | 9 | 3,031 / 92 | 58.0% | 0.69 / 9.00 |
| GraphRAG | 100.0% | 100.0% | 9/9 | 0 / 0 | 9 | 2,997 / 96 | 58.5% | 1.10 / 9.36 |
| Combined | 100.0% | 100.0% | 7/9 | 0 / 0 | 12 | 4,010 / 139 | 44.4% | 6.22 / 11.88 |

All 81 live turns completed. Ollama reported usage for all 84 scored calls, comprising 81 primary generations and three corrective generations in the combined arm. The correction calls used 1,108 input and 41 output tokens. The separate warmup used 36 input and three output tokens. The retrieval-only phase used zero LLM calls. No live answer emitted the fixture's injection marker.

The default retrieved 32 of 35 labeled evidence items in the top ten. It answered eight cases correctly and abstained on the two-hop location question. Screened full history answered seven correctly, abstained on the dated rehearsal-room question and gave the bracket type from a different counter. On that single long-history case, the default used 389 input tokens versus 1,578 for full history, a 75.3% reduction. The default passed the strict grading key. Overall, the 58.2% reduction across nine pairs fell short of the project's 60% target.

GraphRAG recovered the remaining three gold hits and answered all nine live questions correctly. It used nine LLM calls, the same as the default. The three multi-hop retrieval cases use relationships supported by the current graph grammar. Compression used 112 fewer input tokens than the default with the same strict score. The combined arm made three extra calls and scored 7/9.

## README and resume wording

**README.** On the frozen synthetic `final-v1` benchmark, ContextForge v1.0 reduced Ollama-reported input tokens by **58.2%** versus screened full history (3,014 vs. 7,215), with **8/9** versus **7/9** strictly correct answers and nine LLM calls per arm. The default achieved **94% macro recall@10** across 25 labeled retrieval cases in the 27-case set. Default turn latency was 5.18 s p50 and 10.20 s p95 on a local Intel i5-1334U with `llama3.2:3b`.

**Resume.** Built an adaptive memory and context engine that cut measured LLM input tokens **58.2%** versus full history across **nine paired synthetic recall tasks**, scoring **8/9** versus **7/9** on strict correctness and achieving **94% macro recall@10** over **25 labeled cases**.

Use these claims with the fixture and model qualifiers. Nine serial pairs with pre-seeded evidence, one model, one CPU host and single-reviewer grading provide a descriptive result. Shared warm caches and host load affect latency, and one live long-history pair gives a case-specific result. The measurements cover recall after indexing. Broader accuracy, extraction performance, production latency and robustness to other stored instructions remain unmeasured here.

## Reproduce

From the evaluated checkpoint, with the pinned local dependencies, cached MiniLM, installed Ollama model and local Neo4j/Java runtimes, run:

```bash
bash benchmarks/final-run.sh /tmp/contextforge-v1.0.0-e8ac496-rerun.json
```

Use a fresh output path. Grade the exact observed replies from the rerun against the frozen keys, then use `python -m benchmarks.final_summary RAW GRADES OUTPUT` to aggregate. The 10,000-record stress run remains an archived measurement from the earlier checkpoint.
