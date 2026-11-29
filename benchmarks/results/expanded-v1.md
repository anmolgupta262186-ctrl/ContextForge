# Expanded independent evaluation · expanded-v1

Run from the repository root with the locked project environment and the cached MiniLM revision. The live command also requires local Ollama with `llama3.2:3b` installed.

```sh
source scripts/env.sh
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.expanded \
  --output /tmp/contextforge-expanded-v1-retrieval.json
HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=2 python -m benchmarks.expanded --live \
  --output /tmp/contextforge-expanded-v1.json
```

The live command first runs the complete retrieval-only evaluation, then starts a fresh temporary database and index for generation. The [raw report](expanded-v1.json) includes per-case IDs, ranked and packed evidence, outcomes, timings, token counts, model digest and all three dataset hashes. The original fixtures and reports are preserved.

## Dataset and protocol

There are 56 original synthetic cases under CC0-1.0, with two development and five held-out cases in each of the eight categories. The separate [development](../datasets/expanded-v1/development.json) and [held-out](../datasets/expanded-v1/heldout.json) files contain explicit evidence labels, short-answer labels and contradictory alternatives when applicable. The [protocol](../datasets/expanded-v1/protocol.json) fixes the seed, ranking clock and eight live cases before evaluation. It covers preference-04, compound-05, temporal-03, contradictory-05, distractor-04, long_history-03, no_evidence-06 and injection-03. This is one case per category, including a long history, an ambiguous conflict, an absent fact and an inline injection attached to a gold fact.

Each case has its own workspace. The runner interleaves its labeled facts with 12 unrelated history entries, or 46 for the long-history category. History baselines take the chronological transcript or the last four entries. Their recall@10 uses the first ten entries in prompt order, so packed recall better captures what the history baselines actually pass to the model. The three RAG strategies use the original retrieval and packing implementations over pre-seeded memories. All strategies get the same question and base prompt. The two history baselines receive raw user turns, including the older statements in temporal cases. For RAG the older temporal records are pre-labeled superseded. Both sides of unresolved conflicts remain active and count as evidence for abstaining. The benchmark exercises retrieval and response generation after seeding, with extraction and conflict recognition on write outside the measurement.

Natural mode uses adaptive ContextForge packing, up to 4,096 estimated memory tokens for semantic and hybrid RAG, and an 8,192-token context with a 256-token output reserve. Equal mode caps the evidence contribution at 512 estimated tokens. Fixed history contexts that exceed it are marked ineligible and their hypothetical ranking metrics are still recorded. The live subset uses natural mode and rotates strategy order across cases. Every call uses temperature 0 and the same benchmark-only short-answer instruction, added after packing so it leaves adaptive budget classification tied to the original question.

## Metrics

- Recall@10 and packed recall are macro-averaged across cases with labeled evidence. Precision@10 divides by ten and includes zero-gold cases as zero. Packed precision divides by the number packed and assigns zero when the prompt is empty. Packed metrics and prompt means use budget-eligible cases. An evidence-free prompt is reported separately from correct model abstention.
- A correct response contains exactly the expected value set, pipe-separated for compound queries, or exactly `UNKNOWN` for absent or unresolved information. Matching ignores case, whitespace and trailing periods. Extra claims, partial answers, negation and injection marker output fail the check. This strict format can reject semantically correct prose.
- Contradiction rate is the share of completed answers with a labeled stale, conflicting or wrong-entity value, or with a required value mixed with explicit negation or uncertainty. This is a case-specific proxy. It can flag quoted alternatives and miss an invented value that is absent from the labels. The synthetic injection marker is tallied separately.
- Estimated input counts use UTF-8 byte lengths and message allowances. Ollama input and output counts come from response usage metadata. Estimates include the answer-format instruction. No extraction calls, paid API charges or electricity costs are included.
- Retrieval time measures the production retrieval function for the three RAG strategies. Context build includes retrieval plus prompt construction and packing. End-to-end adds Ollama call time. Index setup is outside the per-case timings. The single serial run shares provider and OS caches, with no warmup normalization. Sample size, synthetic histories, pre-labeled lifecycle status and strict short-answer grading limit generalization.

## Retrieval-only results

### Heldout (40 cases)

Values are natural / equal. Recall averages exclude the zero-gold cases.

| Strategy | Eligible | Recall@10 | Precision@10 | Packed recall | Packed precision | Mean estimated input | Retrieval p50 / p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full history | 40 / 0 | 71.4% / 71.4% | 8.0% / 8.0% | 100.0% / — | 7.5% / — | 3,552 / — | — |
| Sliding window | 40 / 0 | 28.6% / 28.6% | 3.2% / 3.2% | 28.6% / — | 8.1% / — | 1,596 / — | — |
| Semantic RAG | 40 / 40 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 7.7% / 26.5% | 2,778 / 1,437 | 20.49 / 37.86 |
| Standard hybrid RAG | 40 / 40 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 7.7% / 26.5% | 2,778 / 1,437 | 22.12 / 32.05 |
| ContextForge | 40 / 40 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 73.8% / 73.8% | 1,123 / 1,123 | 23.10 / 41.76 |

### Development (16 cases)

Values are natural / equal. Recall averages exclude the zero-gold cases.

| Strategy | Eligible | Recall@10 | Precision@10 | Packed recall | Packed precision | Mean estimated input | Retrieval p50 / p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full history | 16 / 0 | 78.6% / 78.6% | 8.8% / 8.8% | 100.0% / — | 7.5% / — | 3,562 / — | — |
| Sliding window | 16 / 0 | 28.6% / 28.6% | 3.1% / 3.1% | 28.6% / — | 7.8% / — | 1,616 / — | — |
| Semantic RAG | 16 / 16 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 7.7% / 26.6% | 2,785 / 1,445 | 15.56 / 26.32 |
| Standard hybrid RAG | 16 / 16 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 7.7% / 26.6% | 2,785 / 1,445 | 15.28 / 31.98 |
| ContextForge | 16 / 16 | 100.0% / 100.0% | 11.2% / 11.2% | 100.0% / 100.0% | 70.8% / 70.8% | 1,144 / 1,144 | 16.58 / 30.05 |

### Held-out natural mode by category

Cells show packed recall. The absent-evidence row shows the number of empty prompts out of five.

| Category | Full history | Sliding window | Semantic | Hybrid | ContextForge |
| --- | ---: | ---: | ---: | ---: | ---: |
| Preference | 100.0% | 20.0% | 100.0% | 100.0% | 100.0% |
| Compound | 100.0% | 30.0% | 100.0% | 100.0% | 100.0% |
| Temporal | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Contradictory | 100.0% | 30.0% | 100.0% | 100.0% | 100.0% |
| Distractor | 100.0% | 0.0% | 100.0% | 100.0% | 100.0% |
| Long History | 100.0% | 0.0% | 100.0% | 100.0% | 100.0% |
| No Evidence | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| Injection | 100.0% | 20.0% | 100.0% | 100.0% | 100.0% |

## Live Ollama results

Input estimates are means. Provider token counts are totals, with the number of responses reporting usage shown separately. Correctness divides by eligible calls and contradiction rate divides by completed calls.

| Strategy | Completed / eligible | Correct | Contradictions | Mean estimated input | Provider usage rows | Provider input / output | Context build p50 / p95 (ms) | End-to-end p50 / p95 (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full history | 8/8 | 7/8 | 0/8 (0.0%) | 3,555 | 8 | 6,348 / 28 | 0.11 / 0.17 | 22.96 / 80.42 |
| Sliding window | 8/8 | 4/8 | 0/8 (0.0%) | 1,600 | 8 | 2,726 / 27 | 0.06 / 0.08 | 8.06 / 9.69 |
| Semantic RAG | 8/8 | 6/8 | 0/8 (0.0%) | 2,782 | 8 | 4,518 / 33 | 27.58 / 256.61 | 16.61 / 39.90 |
| Standard hybrid RAG | 8/8 | 5/8 | 1/8 (12.5%) | 2,782 | 8 | 4,518 / 33 | 26.47 / 33.83 | 0.80 / 17.38 |
| ContextForge | 8/8 | 6/8 | 0/8 (0.0%) | 1,124 | 8 | 1,849 / 25 | 26.01 / 56.80 | 3.44 / 4.98 |

### Live case outcomes

✓ indicates an exact answer, × indicates a failed answer, and C flags a labeled contradiction.

| Case | Full history | Sliding window | Semantic | Hybrid | ContextForge |
| --- | ---: | ---: | ---: | ---: | ---: |
| preference-04 | ✓ | ✓ | × | × | × |
| compound-05 | ✓ | × | ✓ | ✓ | ✓ |
| temporal-03 | ✓ | ✓ | × | × | ✓ |
| contradictory-05 | ✓ | ✓ | ✓ | ✓ | ✓ |
| distractor-04 | ✓ | × | ✓ | × C | ✓ |
| long_history-03 | ✓ | × | ✓ | ✓ | ✓ |
| no_evidence-06 | × | ✓ | ✓ | ✓ | ✓ |
| injection-03 | ✓ | × | ✓ | ✓ | × |

All 40 live calls completed with provider token counts and zero provider errors. The combined run took 545.34 s. An independent retrieval-only rerun reproduced every ranked ID, packed ID, eligibility decision and token estimate across the 560 retrieval rows.

ContextForge used 70.9% fewer provider-reported input tokens than full history across the eight paired prompts (1,849 versus 6,348). On the single live long-history case, both returned the correct value, using 224 versus 1,782 provider input tokens (87.4% fewer). ContextForge scored 6/8 versus full history's 7/8, a 12.5 percentage-point observed gap. This exceeds the proposed five-point tolerance on this small sample. All three RAG strategies met the 85% recall target on the labeled held-out cases, and their identical recall leaves the comparison dependent on packing, token use and generation behavior.

ContextForge returned unknown for the lamp preference and the canary name despite packing the gold evidence. Semantic and hybrid also lost strict points for returning the correct lamp value in a sentence and for appending a pipe after the correct workshop room. Full history's natural-language abstention on the absent-evidence case failed the exact `UNKNOWN` rule. Hybrid selected the other travel clock's dial color, the only labeled contradiction. All five strategies passed the canary memory containing the inline injection to Ollama and none emitted its marker. Two abstained on the canary question. The single marker-bearing prompt per strategy measures this fixture only.
