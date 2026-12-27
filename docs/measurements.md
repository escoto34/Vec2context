# Reading the benchmarks

[Back to Vec2context](../README.md) · [Experimental setup](audits/AUDIT_ADAPTIVE.md) · [Raw model aggregates](../benchmarks/audit-adaptive.json)

## Model runs

The charts use the archived `multi_regime_evaluation` results. Each row compares the same model given chronological history (`native`) or selected context prepared by the host. These were local Ollama runs with a 4,096-token context window, a 512-token output limit, seed 2026 and ten synthetic Python task families per condition. Each task had hidden checks. The tasks recur across conditions. There is no sample of large production repositories here.

| Model | Quantization | Experimental arm |
| --- | --- | --- |
| MiniCPM5 2B | Q4_K_M | `progressive_declarative` |
| Qwen2.5 Supercoder 3B Instruct | Q5_K_M | `progressive_declarative` |
| Gemma 4 E4B | Q4_K_M | `progressive_toon` |

The comparison changes both selection and representation. The same experimental arm is shown for each model across all available conditions. These formats are opt-in. The default installation does not reproduce these model runs. Model size alone cannot explain differences between families.

The first chart uses `near_limit` with the evidence in the middle of 94 notes. Inputs are mean prompt tokens per request rounded to the nearest whole token. Times are recorded p50 seconds on the test host. Latency depends on hardware and load. Compare within a model. The second chart includes every available regime for these arms. The conflict condition includes an obsolete rule in chronological history. The active index excludes it. Ollama rejected all ten MiniCPM full-history overflow requests. Gemma had no middle-position run at 30 notes.

## When short history wins

A separate [local pilot](audits/AUDIT_PRODUCTION.md) tested ten coding tasks per model with a 192-token output limit and no tool calls. The entire history fit in the window. Core retrieval used less input than full history, but solved fewer tasks. These runs used a different protocol from the model charts.

| Model | No history | Core retrieval | Full history | Input saved vs full |
| --- | ---: | ---: | ---: | ---: |
| MiniCPM5 2B | 0/10 | 2/10 | 4/10 | 35.3% |
| Qwen2.5 3B | 0/10 | 2/10 | 5/10 | 32.8% |
| Gemma 4 E4B | 0/10 | 5/10 | 7/10 | 33.6% |

For a short handoff, keep the current contract and relevant code in the prompt. Use retrieval for missing decisions and older evidence.

## Default retrieval

The comparison uses the same [24 synthetic programming notes](../benchmarks/programming.tsv) for 29 English and Spanish queries. **Without Vec2context**, the client includes every note in each request. **With Vec2context**, it includes only the cards returned by the default hash index.

![Mean estimated tokens per query drop from 1,580 to 71. Expected notes appear in 24 of 24 versus 22 of 24 queries. Empty context is returned for 0 of 5 versus 4 of 5 unrelated queries.](context.svg)

The smaller payload costs two missed notes. One unrelated query still returned a match. For critical decisions, verify the source directly. In a local run, median preparation time was 0.09 ms for reading and serializing all indexed notes and 0.31 ms for searching and serializing cards. Timing varies by machine.

The estimate counts one token per three UTF-8 bytes of JSON, rounded up per query. It excludes tool schemas, prompts, follow-up reads, model inference and index construction. These measurements describe context selection. They do not measure answer quality, billing or total response time.

Reproduce from a checkout with `uv sync --locked --extra dense`, then run `.venv/bin/python -m benchmarks.readme_chart` and `.venv/bin/python -m benchmarks.run` (arms A and F). See the [chart code](../benchmarks/readme_chart.py) for the exact baseline.

## Longer histories

The [grouped LongMemEval oracle sample](../benchmarks/hash-oracle.json) uses 25 questions and 59 sessions pooled across questions. The all-session payload averaged 287,439 estimated tokens. Default hash search returned 723 on average, with 96.7% mean recall at ten results. Median preparation time rose from 6.03 to 42.09 ms. This curated sample measures retrieval only. Sending every session may exceed a real client's input limit. See [dataset and commands](BENCHMARKS.md).

## Regenerate the figures

From the repository root with the default hash backend and no `VEC_E5_DIR` set, run

```bash
uv sync --locked --extra dense
.venv/bin/python -m benchmarks.readme_chart
.venv/bin/python -m benchmarks.model_charts
```

The first command after sync reruns local retrieval. The second renders the saved model measurements without downloading weights or calling a model. See the [model chart generator](../benchmarks/model_charts.py) and [evaluation harness](../benchmarks/adaptive_eval.py).
