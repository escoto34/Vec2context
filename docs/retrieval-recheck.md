# Retrieval performance and evidence selection

[Paired timings](../benchmarks/results/paired.json) · [Quality](../benchmarks/results/ablation.json) · [Reader scores](../benchmarks/results/replays.json) · [Reproduction](#reproduction)

The default pipeline preserved all ordered lists in the paired comparison. The adaptive ranking experiment stays off by default. It recovered more labeled sessions, with higher input cost and no measured gain in exact answers from the local reader.

## Timing

Median and range in milliseconds per operation or batch. The reference is the trusted source checkout named in the reproduction commands. These measurements used a shared host. Check the ranges before interpreting small differences.

<!-- timings -->
| Workload | Reference | Current |
| --- | --- | --- |
| graph | 0.63 (0.59–0.79) | 0.18 (0.17–0.32) |
| terms ascii | 0.51 (0.50–0.59) | 0.19 (0.18–0.27) |
| terms spanish | 0.73 (0.72–1.05) | 0.50 (0.49–0.62) |
| terms cjk | 0.25 (0.24–0.25) | 0.17 (0.17–0.36) |
| terms mixed | 0.16 (0.15–0.16) | 0.10 (0.10–0.11) |
| programming | 17.45 (17.06–25.68) | 16.68 (15.66–21.40) |
| api programming | 46.17 (41.60–49.77) | 46.95 (42.68–49.72) |
| transfer | 10.75 (10.30–16.15) | 13.44 (9.85–14.99) |
| archive | 140.41 (129.14–162.05) | 137.03 (123.46–176.23) |
| api archive | 333.48 (316.80–429.57) | 321.35 (311.44–363.57) |
| linked | 24.29 (22.96–25.75) | 20.84 (20.19–21.97) |
| oracle | 1163.65 (1104.17–1270.85) | 413.16 (410.37–443.37) |
<!-- /timings -->

## Retrieval quality

See the [475-query results](ablation.md#longmemeval--475-additional-queries-with-hash-vectors) for both budgets, including all combined interventions.

Initial fixtures at 800 tokens. Each pair gives the default and adaptive results.

<!-- adaptive -->
| Backend | Fixture | Recall@10 | Mean tokens |
| --- | --- | --- | --- |
| hash | programming | 91.67% / 91.67% | 70.90 / 70.90 |
| hash | transfer | 83.33% / 83.33% | 35.45 / 35.45 |
| hash | archive | 91.67% / 91.67% | 118.24 / 118.24 |
| hash | linked | 100.00% / 100.00% | 82.50 / 82.50 |
| hash | oracle | 96.67% / 96.67% | 723.08 / 723.08 |
| e5 | programming | 91.67% / 91.67% | 70.76 / 70.76 |
| e5 | transfer | 88.89% / 88.89% | 35.41 / 35.41 |
| e5 | archive | 87.50% / 87.50% | 71.93 / 71.93 |
| e5 | linked | 100.00% / 100.00% | 82.50 / 82.50 |
| e5 | oracle | 98.67% / 98.67% | 708.60 / 708.64 |
<!-- /adaptive -->

## Why the adaptive policy stays optional

Set `VEC_ADAPTIVE_CUTOFF=1` in the host environment to test it. By default the 55% cutoff and existing exceptions apply. In mode F, the experiment also considers the top three lexical matches for queries with at least six distinct search terms or a comparison or aggregation cue. A rescued note must match at least two distinct query terms in its title, keywords or body. The candidate scope, level filter, ranking, duplicate rule, output limit and budget still apply. The experiment never adds an argument to a model-facing tool.

A broad control allowed a single matching term. It sometimes returned “Storage engine” for a missing storage setting. On 16 synthetic title pairs with Qwen 2.5 Supercoder 3B Q4_K_M, the default and broad arms scored 3 and 1 exact pairs. Both had five truncated completions at 64 output tokens. At 192 tokens neither truncated and the same scores held. Requiring two matching terms changed two prompts relative to default, restored the two missing-title answers and tied the default at 3/16. Average input rose from 205.4 to 214.8 model tokens. The small sample, strict answer format and reuse of examples during development limit interpretation. No improvement in generated answers was established.

## Implementation checks

- Search defers near-duplicate term sets until two results can fit, except for the identical-body shortcut. Empty term sets retain their existing behavior. An upper bound from the two set sizes skips impossible Jaccard matches. The threshold remains 90%.
- ASCII text bypasses decomposition. Other text keeps NFKD and filters combining marks using the same Unicode predicate. The paired run verifies 500 randomized strings against the reference.
- The read API and graph traversal count each appended JSON row once. The budget includes list brackets and separators. Rejected rows consume no space. Rebuilding the counter after graph expansion accounts for the changed list.
- The timing harness alternates the reference and current implementation over seven measured rounds after warm-up. It compares ordered outputs on each run. The index uses the same in-memory SQLite database. The API uses synthetic Markdown and the local Python entry point. Each index batch runs all questions twice, with 320 and 800 estimated tokens. API batches run once at the default budget. The graph microbenchmark averages 100 expansions per round. Timing excludes model generation. Treat overlapping ranges as inconclusive.
- The 475 additional LongMemEval queries reuse session pools from the [ablation study](ablation.md). They are development data. Recall measures labeled session coverage. The 25 initial questions and synthetic fixtures also run with the optional E5 backend. The archive comparison includes separate randomized importance and confidence controls.

## Reproduction

Use a trusted checkout of the reference commit. The model command requires a preinstalled local Ollama model. Only synthetic text is sent to loopback. The other runs operate offline after downloading the two pinned public assets.

```sh
uv sync --locked --extra dense
work=$(mktemp -d)
export VEC_HOME="$work/vault"
git archive d055f97 vec2context | tar -x -C "$work"
mv "$work/vec2context" "$work/reference_vec"
.venv/bin/python -m benchmarks.fetch oracle "$work"
.venv/bin/python -m benchmarks.fetch e5 "$work"
PYTHONPATH="$work" .venv/bin/python -m benchmarks.paired_retrieval "$work/oracle.json"
.venv/bin/python -m benchmarks.ablation_holdout "$work/oracle.json"
.venv/bin/python -m benchmarks.cutoff_recheck "$work"
.venv/bin/python -m benchmarks.run
.venv/bin/python -m benchmarks.gate
.venv/bin/python -m benchmarks.lab_recheck --suite retrieval --e5 "$work"
model=hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q4_K_M
.venv/bin/python -m benchmarks.adaptive_reader "$model" 64 --broad
.venv/bin/python -m benchmarks.adaptive_reader "$model" 192 --broad
.venv/bin/python -m benchmarks.adaptive_reader "$model" 192
```

In the data, `full` runs the default path, `adaptive` enables the two-term guard and `broad` enables rescue without that guard. Other names indicate removals. A plus sign combines interventions. Timings are milliseconds. Reader arms 0 and 1 indicate the default and the tested alternative respectively.
