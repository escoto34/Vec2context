# Vec2context benchmarks

[Overview](../README.md) · [Results data](../benchmarks/results/) · [Component ablations](ablation.md) · [Paired implementation checks](retrieval-recheck.md) · [Reproduce](#reproduce)

## Coding with local models

The same Python task receives either the entire chronological history or a selection of project notes. Each cell lists **full history / Vec2context**. Ten tasks per condition, two conditions, six history layouts and three models give 360 attempts. Each task family recurs across layouts. These are related synthetic tasks, so differences of one or two solves need independent confirmation.

<!-- models -->
| History | Model | Solved / 10 | Mean input | p50 s | Truncated | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| 11 notes · early | MiniCPM5 2B | 4 / 5 | 420 / 205 | 2.83 / 2.50 | 0 / 0 | 0 / 0 |
| 11 notes · early | Qwen2.5 3B | 5 / 5 | 409 / 189 | 3.54 / 2.65 | 0 / 0 | 0 / 0 |
| 11 notes · early | Gemma 4 E4B | 9 / 7 | 428 / 208 | 35.00 / 29.62 | 0 / 0 | 0 / 0 |
| 11 notes · middle | MiniCPM5 2B | 4 / 5 | 428 / 229 | 3.13 / 1.67 | 0 / 0 | 0 / 0 |
| 11 notes · middle | Qwen2.5 3B | 4 / 5 | 428 / 215 | 3.60 / 2.33 | 0 / 0 | 0 / 0 |
| 11 notes · middle | Gemma 4 E4B | 9 / 7 | 445 / — | 28.50 / — | 0 / — | 0 / 1 |
| 22 notes · conflict | MiniCPM5 2B | 1 / 4 | 712 / 201 | 3.55 / 1.46 | 0 / 0 | 0 / 0 |
| 22 notes · conflict | Qwen2.5 3B | 1 / 5 | 716 / 187 | 4.91 / 1.96 | 0 / 0 | 0 / 0 |
| 22 notes · conflict | Gemma 4 E4B | 8 / 8 | 746 / 206 | 45.55 / 32.83 | 0 / 0 | 0 / 0 |
| 30 notes · middle | MiniCPM5 2B | 6 / 4 | 948 / 201 | 5.57 / 1.35 | 0 / 0 | 0 / 0 |
| 30 notes · middle | Qwen2.5 3B | 2 / 5 | 955 / 187 | 6.26 / 1.97 | 0 / 0 | 0 / 0 |
| 30 notes · middle | Gemma 4 E4B | 7 / 8 | 996 / 206 | 42.91 / 33.76 | 0 / 0 | 0 / 0 |
| 94 notes · near limit | MiniCPM5 2B | 4 / 4 | 3,060 / 201 | 16.68 / 1.54 | 0 / 0 | 0 / 0 |
| 94 notes · near limit | Qwen2.5 3B | 3 / 5 | 3,104 / 187 | 21.42 / 2.25 | 0 / 0 | 0 / 0 |
| 94 notes · near limit | Gemma 4 E4B | 5 / 7 | 3,227 / 206 | 52.44 / 26.72 | 1 / 0 | 0 / 0 |
| 142 notes · overflow | MiniCPM5 2B | — / 4 | — / 201 | — / 1.00 | — / 0 | 10 / 0 |
| 142 notes · overflow | Qwen2.5 3B | 0 / 5 | 2,050 / 187 | 36.95 / 1.52 | 7 / 0 | 0 / 0 |
| 142 notes · overflow | Gemma 4 E4B | 0 / 8 | 2,051 / 206 | 85.51 / 24.68 | 8 / 0 | 0 / 0 |
<!-- /models -->

A dash marks missing measurements. We omit token, time and truncation summaries for groups with errors. MiniCPM returned HTTP errors for all ten 142-note full-history prompts. One Gemma request with selected context timed out after 120 seconds in the 11-note middle condition. Its solve count includes all ten attempts in the denominator. Truncation counts model responses that reached the output cap. A zero with completed requests means no implementation passed every check. The scorer runs the code inside a network-isolated Bubblewrap sandbox and checks ordinary, boundary and invalid inputs. Median time covers the host request through generation, excluding grading. It can include loading a model. Ollama counts prompt tokens. The benchmark alternates which arm runs first for each task. It uses temperature zero, seed 2026, a 4,096-token window, a 512-token output limit and thinking disabled.

| Model | Installed Ollama tag | Local ID | Selected context |
|---|---|---|---|
| MiniCPM5 2B | `hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M` | `e680c6c9f903` | Declarative |
| Qwen2.5 Supercoder 3B | `hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M` | `84ac3379bb6b` | Declarative |
| Gemma 4 E4B | `gemma4:e4b` | `c6eb396dbd59` | TOON |

The experimental arm uses progressive host retrieval with rank ordering. Both selection and presentation change. The default CLI uses a different search path. The two 11-note conditions use distinct task variants, including different prompts. In the conflict fixture the raw history contains superseded decisions. The active index omits them. A 142-note prompt can exceed the window. Ollama reported about 2,050 input tokens for the full-history Qwen and Gemma runs at this size, so the entire history may not have reached the model. Treat overflow separately from in-window reasoning.

[Model aggregates](../benchmarks/results/models.json) · [Runner](../benchmarks/model_matrix.py) · [Task construction](../benchmarks/adaptive_eval.py)

## Retrieval

The [programming fixture](../benchmarks/programming.tsv) has 24 answerable English and Spanish questions and five unrelated queries. The full-history baseline supplies all 24 notes. The default search, arm F, returns up to ten cards under 800 estimated tokens. It finds 22 expected notes and returns empty context on four unrelated queries. A card has up to 180 characters of summary. Verify the underlying source when a missing detail could change a decision.

### Longer histories

The [LongMemEval oracle sample](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) pools the first 25 questions into 59 shared sessions. Each session is a single document, sometimes longer than the API allows. The remaining 475 questions run in 19 pools of 25 for [cutoff and duplicate checks](ablation.md). We use session IDs as relevance labels. The pools introduce unlabeled distractors and omit dates. This measures session retrieval on development data. It does not reproduce the official QA protocol.

<!-- retrieval -->
| Fixture | Arm | R@10 | P@10 | MRR | nDCG | Tokens | Saved | Empty | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Programming · hash | A | 0.417 | 0.042 | 0.122 | 0.189 | 1,580.0 | 0.00% | 0% | 0.07 | 0.10 |
| Programming · hash | B | 0.917 | 0.092 | 0.917 | 0.917 | 117.2 | 92.58% | 80% | 0.16 | 0.32 |
| Programming · hash | C | 0.833 | 0.083 | 0.812 | 0.818 | 59.6 | 96.23% | 100% | 0.21 | 0.28 |
| Programming · hash | D | 0.917 | 0.092 | 0.917 | 0.917 | 117.2 | 92.58% | 80% | 0.31 | 0.39 |
| Programming · hash | E | 0.917 | 0.092 | 0.917 | 0.917 | 117.2 | 92.58% | 80% | 0.33 | 0.43 |
| Programming · hash | F | 0.917 | 0.092 | 0.917 | 0.917 | 70.9 | 95.51% | 80% | 0.31 | 0.38 |
| Programming · E5 | A | 0.417 | 0.042 | 0.122 | 0.189 | 1,580.0 | 0.00% | 0% | 0.08 | 0.12 |
| Programming · E5 | B | 0.917 | 0.092 | 0.917 | 0.917 | 117.2 | 92.58% | 80% | 0.18 | 0.36 |
| Programming · E5 | C | 0.875 | 0.088 | 0.875 | 0.875 | 68.6 | 95.66% | 80% | 6.46 | 8.53 |
| Programming · E5 | D | 0.917 | 0.092 | 0.917 | 0.917 | 121.9 | 92.29% | 80% | 7.39 | 9.09 |
| Programming · E5 | E | 0.917 | 0.092 | 0.917 | 0.917 | 121.9 | 92.29% | 80% | 7.08 | 8.92 |
| Programming · E5 | F | 0.917 | 0.092 | 0.917 | 0.917 | 70.8 | 95.52% | 80% | 7.00 | 10.01 |
| Sessions · hash | A | 0.180 | 0.040 | 0.066 | 0.099 | 287,439.0 | 0.00% | — | 4.08 | 4.20 |
| Sessions · hash | B | 0.967 | 0.224 | 0.980 | 0.942 | 723.1 | 99.75% | — | 2.46 | 4.74 |
| Sessions · hash | C | 0.000 | 0.000 | 0.000 | 0.000 | 1.0 | 100.00% | — | 0.23 | 0.48 |
| Sessions · hash | D | 0.967 | 0.224 | 0.980 | 0.942 | 723.1 | 99.75% | — | 2.62 | 4.91 |
| Sessions · hash | E | 0.953 | 0.220 | 0.880 | 0.877 | 723.3 | 99.75% | — | 24.31 | 26.95 |
| Sessions · hash | F | 0.967 | 0.224 | 0.980 | 0.942 | 723.1 | 99.75% | — | 7.18 | 9.72 |
| Sessions · E5 | A | 0.180 | 0.040 | 0.066 | 0.099 | 287,439.0 | 0.00% | — | 4.26 | 4.54 |
| Sessions · E5 | B | 0.967 | 0.224 | 0.980 | 0.942 | 723.1 | 99.75% | — | 2.52 | 4.93 |
| Sessions · E5 | C | 0.533 | 0.132 | 0.720 | 0.555 | 218.3 | 99.92% | — | 8.65 | 10.87 |
| Sessions · E5 | D | 0.987 | 0.228 | 1.000 | 0.962 | 722.8 | 99.75% | — | 11.51 | 14.11 |
| Sessions · E5 | E | 0.973 | 0.224 | 0.900 | 0.898 | 723.4 | 99.75% | — | 35.86 | 38.93 |
| Sessions · E5 | F | 0.987 | 0.228 | 1.000 | 0.962 | 708.6 | 99.75% | — | 17.52 | 22.97 |
<!-- /retrieval -->

| Arm | Selection method |
|---|---|
| A | All notes in ID order. Full context includes all targets, although ranking metrics only score the first ten. |
| B | SQLite FTS5 with BM25 weights of 3 for title, 2 for keywords and 1 for body |
| C | Exact cosine search using signed hash features or local E5 vectors |
| D | Reciprocal rank fusion of B and C with constant 60 |
| E | Fusion with lexical overlap scoring |
| F | Default fusion, level and confidence weighting, relative cutoff, duplicate filtering and direct links |

For F, scores include importance. Results below 55% of the best score are dropped unless protected by the segmented lexical rule. The initial list is capped at two plus the number of unique search terms and bounded by the request limit. The optional [adaptive cutoff](retrieval-recheck.md) is disabled. The hash backend uses 768 dimensions. [Multilingual E5 small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx) uses a quantized ONNX model, masked mean pooling and two CPU threads. Long inputs use overlapping windows. The output keeps the strongest window per session. The data includes fixed, Markdown and code boundaries and a separate late-evidence threshold sweep.

Recall, precision, mean reciprocal rank and normalized discounted cumulative gain are macro averages at ten over positive queries. Precision divides by ten even when fewer cards fit. Empty is the fraction of negative queries returning no cards. The token estimate rounds UTF-8 bytes of JSON up in groups of three. It excludes prompts, tool descriptions, follow-up reads and model output. The index is reopened before three query passes. Times include serializing the list.

[Full retrieval data](../benchmarks/results/retrieval.json) · [Scoring code](../benchmarks/run.py)

## API and scale

The Python API writes 24 notes to a disposable Markdown vault and opens a new connection for each read. The four conflict checks use known synthetic contradictions.

<!-- workflow -->
| Backend | Recovered | Mean store ms | Mean read ms | Conflicts detected |
| --- | --- | --- | --- | --- |
| Hash | 91.67% | 2.67 | 1.85 | 4 / 4 |
| E5 | 91.67% | 33.86 | 5.68 | 4 / 4 |
<!-- /workflow -->

The scale test measures exact marker lookup over synthetic Markdown files. The cold column includes indexing. The other timings cover repeated local API calls with one match per query. Each mode runs in a fresh process. `events` enables Linux filesystem events. `large` also enables the larger record cache. The watcher column shows whether the watcher actually remained active. Larger histories can exceed the default cache limit. The speed and memory trade-off depends on the filesystem and workload.

<!-- scale -->
| Notes | Mode | Samples | Watcher active | Cold s | p50 ms | p95 ms | p99 ms | Peak MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,000 | default | 100 | no | 0.23 | 11.89 | 17.30 | 19.45 | 57.8 |
| 1,000 | events | 100 | yes | 0.25 | 5.90 | 8.93 | 10.70 | 58.3 |
| 1,000 | large | 100 | yes | 0.23 | 4.89 | 7.86 | 9.40 | 58.3 |
| 5,000 | default | 40 | no | 1.05 | 126.22 | 157.00 | 158.23 | 80.3 |
| 5,000 | events | 40 | no | 1.13 | 124.37 | 147.54 | 152.79 | 80.2 |
| 5,000 | large | 40 | yes | 1.19 | 11.99 | 13.34 | 15.05 | 80.6 |
| 10,000 | default | 100 | no | 2.54 | 605.43 | 661.67 | 697.26 | 104.7 |
| 10,000 | events | 100 | no | 2.11 | 672.87 | 748.83 | 772.20 | 104.9 |
| 10,000 | large | 100 | yes | 1.87 | 18.96 | 19.71 | 25.04 | 108.0 |
<!-- /scale -->

[Scale data](../benchmarks/results/scale.json) · [Cache behavior](PERFORMANCE_RECORD_CACHE.md) · [Lab checks](audits/AUDIT_LAB_FINAL.md)

## Reader, repair and replay

The reader compares full, selected and empty context on the same 29 programming questions. A normalized exact answer is required. The repair and replay suites use separate checks for synthetic implementation tasks, checkpoint handoffs, deliberately broken prior code, and source identifiers from installed packages. Each condition has its own denominator. The checked table includes first attempts only. Longer retries remain separate in the data. The tasks, model settings and scoring rules differ across suites. Adding their success counts together would hide those differences.

<!-- replays -->
| Model | Suite | Condition | Correct | Attempts |
| --- | --- | --- | --- | --- |
| MiniCPM5 2B | reader | full | 17 | 29 |
| MiniCPM5 2B | reader | hybrid | 7 | 29 |
| MiniCPM5 2B | reader | none | 5 | 29 |
| MiniCPM5 2B | hidden | F | 2 | 6 |
| MiniCPM5 2B | hidden | empty | 0 | 6 |
| MiniCPM5 2B | hidden | full | 2 | 6 |
| MiniCPM5 2B | hidden | recent | 0 | 6 |
| MiniCPM5 2B | checked | checked | 1 | 4 |
| MiniCPM5 2B | checked | checked_example | 2 | 4 |
| MiniCPM5 2B | checked | example | 2 | 4 |
| MiniCPM5 2B | checked | latest | 1 | 4 |
| MiniCPM5 2B | checked | latest_example | 2 | 4 |
| MiniCPM5 2B | checked | omitted | 2 | 4 |
| MiniCPM5 2B | prior | broken | 0 | 3 |
| MiniCPM5 2B | prior | correct | 1 | 3 |
| MiniCPM5 2B | prior | feedback | 0 | 3 |
| MiniCPM5 2B | prior | omitted | 0 | 3 |
| MiniCPM5 2B | resumed | full | 1 | 3 |
| MiniCPM5 2B | resumed | initial | 1 | 3 |
| MiniCPM5 2B | resumed | recent | 0 | 3 |
| MiniCPM5 2B | resumed | resume | 1 | 3 |
| MiniCPM5 2B | labels | initial | 1 | 3 |
| MiniCPM5 2B | labels | labeled | 1 | 3 |
| MiniCPM5 2B | labels | resume | 1 | 3 |
| MiniCPM5 2B | source | F | 10 | 12 |
| MiniCPM5 2B | source | empty | 0 | 12 |
| MiniCPM5 2B | source | recent | 4 | 12 |
| Qwen2.5 3B | reader | full | 14 | 29 |
| Qwen2.5 3B | reader | hybrid | 12 | 29 |
| Qwen2.5 3B | reader | none | 5 | 29 |
| Qwen2.5 3B | hidden | F | 2 | 6 |
| Qwen2.5 3B | hidden | empty | 0 | 6 |
| Qwen2.5 3B | hidden | full | 1 | 6 |
| Qwen2.5 3B | hidden | recent | 0 | 6 |
| Qwen2.5 3B | checked | checked | 3 | 4 |
| Qwen2.5 3B | checked | checked_example | 3 | 4 |
| Qwen2.5 3B | checked | example | 3 | 4 |
| Qwen2.5 3B | checked | latest | 3 | 4 |
| Qwen2.5 3B | checked | latest_example | 2 | 4 |
| Qwen2.5 3B | checked | omitted | 2 | 4 |
| Qwen2.5 3B | prior | broken | 0 | 3 |
| Qwen2.5 3B | prior | correct | 0 | 3 |
| Qwen2.5 3B | prior | feedback | 0 | 3 |
| Qwen2.5 3B | prior | omitted | 0 | 3 |
| Qwen2.5 3B | resumed | full | 0 | 3 |
| Qwen2.5 3B | resumed | initial | 0 | 3 |
| Qwen2.5 3B | resumed | recent | 0 | 3 |
| Qwen2.5 3B | resumed | resume | 0 | 3 |
| Qwen2.5 3B | labels | initial | 0 | 3 |
| Qwen2.5 3B | labels | labeled | 0 | 3 |
| Qwen2.5 3B | labels | resume | 0 | 3 |
| Qwen2.5 3B | source | F | 8 | 12 |
| Qwen2.5 3B | source | empty | 0 | 12 |
| Qwen2.5 3B | source | recent | 3 | 12 |
| Gemma 4 E4B | reader | full | 9 | 29 |
| Gemma 4 E4B | reader | hybrid | 9 | 29 |
| Gemma 4 E4B | reader | none | 5 | 29 |
| Gemma 4 E4B | hidden | F | 5 | 6 |
| Gemma 4 E4B | hidden | empty | 0 | 6 |
| Gemma 4 E4B | hidden | full | 2 | 6 |
| Gemma 4 E4B | hidden | recent | 0 | 6 |
| Gemma 4 E4B | checked | checked | 3 | 4 |
| Gemma 4 E4B | checked | checked_example | 4 | 4 |
| Gemma 4 E4B | checked | example | 1 | 4 |
| Gemma 4 E4B | checked | latest | 2 | 4 |
| Gemma 4 E4B | checked | latest_example | 2 | 4 |
| Gemma 4 E4B | checked | omitted | 1 | 4 |
| Gemma 4 E4B | prior | broken | 0 | 3 |
| Gemma 4 E4B | prior | correct | 2 | 3 |
| Gemma 4 E4B | prior | feedback | 0 | 3 |
| Gemma 4 E4B | prior | omitted | 0 | 3 |
| Gemma 4 E4B | resumed | full | 0 | 3 |
| Gemma 4 E4B | resumed | initial | 0 | 3 |
| Gemma 4 E4B | resumed | recent | 0 | 3 |
| Gemma 4 E4B | resumed | resume | 0 | 3 |
| Gemma 4 E4B | labels | initial | 0 | 3 |
| Gemma 4 E4B | labels | labeled | 1 | 3 |
| Gemma 4 E4B | labels | resume | 0 | 3 |
| Gemma 4 E4B | source | F | 11 | 12 |
| Gemma 4 E4B | source | empty | 0 | 12 |
| Gemma 4 E4B | source | recent | 2 | 12 |
<!-- /replays -->

The reader uses the programming fixture with bracketed answer values and a 64-token response limit. The five unrelated questions expect `UNKNOWN`. The empty-context runs answered all five correctly. For the repository QA controls, each model faced three questions under six policies and two seeds. The additional two-file question used seven policies and two seeds. All 42 two-file attempts failed exact matching. These small controls give little evidence of transfer to new repositories.

[Replay data, calibration, tool controls, coverage and repository QA](../benchmarks/results/replays.json) · [Deterministic controls](../benchmarks/results/controls.json) · [Lab data](../benchmarks/results/lab.json)

## Reproduce

Run from a full Git checkout on Linux. The reference comparison needs commit `d055f97`. The host used an Intel Core i7-10850H, 12 logical CPUs, a 4 GiB Quadro T1000, Python 3.12.13 and SQLite 3.53.1. Some CPU-only suites ran concurrently with inference on a shared host. Treat timings as local observations. The model comparisons ran serially.

Install uv, the system Python interpreter and Bubblewrap with unprivileged user namespaces. Use a disposable machine that supports the [isolated grader](CODING_LAB.md#optional-rootless-arch-grader). For inference, have the three tags above and the Q4_K_M variant of Qwen Supercoder 3B available in local Ollama. The Q4 variant is used only for the adaptive cutoff probe. The benchmark runner never pulls models from Ollama. The offline group explicitly downloads the pinned E5 and LongMemEval assets and verifies their hashes before local evaluation.

```bash
uv sync --locked --extra dense --extra events
uv pip install --python .venv/bin/python catboost==1.2.8
bash scripts/benchmarks.sh all
```

Choose `offline`, `models` or `replays` in place of `all` to run one group. The script prints a private working directory under the Git-ignored `.bench-work/`. Keep its raw model responses, scratch files and vaults out of Git. [Collection](../benchmarks/collect.py) checks completeness before updating the public data. The separate [80,000-trial design](CODING_LAB.md) requires ten configured model slots and is excluded from these local measurements.

To resume interrupted inference on the same checkout and model tags, set `work` to the private directory printed by the script. Run only the affected group. The coding matrix resumes individual trials and the replay runner resumes completed suites.

```bash
export VEC_HOME="$work/vault"
.venv/bin/python -m benchmarks.model_matrix "$work/model-work" --resume > "$work/models.json"
.venv/bin/python -m benchmarks.collect "$work" --group models
.venv/bin/python -m benchmarks.replay_matrix "$work/replays"
.venv/bin/python -m benchmarks.collect "$work" --group replays
```

To regenerate the figures and tables from the checked-in data without model inference or downloads, use the standard dense environment.

```bash
.venv/bin/python -m benchmarks.readme_chart
.venv/bin/python -m benchmarks.model_charts
.venv/bin/python -m benchmarks.report
```
