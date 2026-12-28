# Local Lab evaluation

[Methods and reproduction](../BENCHMARKS.md) · [Experiment register](../LAB_RECHECK.md) · [Review matrix](../REVIEW_IMPLEMENTATION_MATRIX.md) · [Historical snapshot](../../benchmarks/audit-lab-final.json)

The local run uses disposable vaults. The harness clears inherited Vec2context settings before each isolated suite. Linux filesystem events, the quantized E5 model and CatBoost 1.2.8 were available.

| Measurement | Evidence |
| --- | --- |
| Journal, manifest, usage, record cache and validity | [Storage results](../../benchmarks/results/lab.json). Recovery succeeded at all 23 injected failure positions. |
| Policy, transfer, coverage, progressive selection, context budgets, telemetry, model profiles and formatting | [Lab results](../../benchmarks/results/lab.json). The same file includes advanced indexing and compaction. |
| Hash and E5 search, fixed and structure-aware windows, API recovery and late evidence | [Retrieval results](../../benchmarks/results/retrieval.json) |
| Search latency and memory under three cache configurations | [Scale matrix](../../benchmarks/results/scale.json) |
| Retrieval, source, replay and policy controls | [Deterministic controls](../../benchmarks/results/controls.json), including 6,670 equivalence comparisons |
| Index and API interventions | [Component ablations](../ablation.md) and [paired timings](../retrieval-recheck.md) |
| Local generation | [Coding tasks](../BENCHMARKS.md#coding-with-local-models) and [reader and replay results](../BENCHMARKS.md#reader-repair-and-replay) |

Synthetic workloads cannot establish effectiveness across real multi-developer projects. Client tokenizers and live client telemetry require separate validation. The [external ten-model protocol](../CODING_LAB.md) remains a separate experiment.
