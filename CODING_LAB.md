# Vec2context Core candidate and Lab evaluation (phase 10)

`VEC_CONTEXT_POLICY=core` is a candidate alias of `adaptive` with conservative preventive retrieval, evidence warnings, guarded model writes and no multi-hop expansion. `lab` keeps the graph available. The old default (`off`) remains unchanged; no implementation is removed. One codebase prevents two versions diverging before independent evidence exists.

## Evidence obtained locally

100 synthetic coding cases (ten task families with ten related variants), each with two target memories and nine distractors. Four retrieval arms, 400 searches. This is not an LLM benchmark. Graph relations are authored by the fixture; production-quality graph extraction is not tested. The four searches were warm-index queries on fresh per-arm scopes using FTS5 and a test-only NumPy substitute for sqlite-vec. The corpus is a development set, not an independent real repository dataset.

| arm | recall | both facts | precision | mean estimated item tokens |
|---|---:|---:|---:|---:|
| raw | 46% | 40% | 47.33% | 71.36 |
| raw + graph | 46% | 40% | 47.33% | 80.33 |
| preventive | 81% | 73% | 80.50% | 111.36 |
| preventive + graph | 81.5% | 74% | 80.83% | 127.03 |

The graph is still available, but the incremental benefit was small on these tasks. Preventive recall was weak for release (45%) and retention (50%); cache recall regressed from 100% to 95% without graph. These failures need independent validation rather than tuning and reporting on the same cases.

Separate deterministic risks: 10 stale anchors per policy; off and warn allowed all 10 changed reads (warn flagged all 10); strict rejected all 10 and allowed all 10 unrelated edits. Ten scripted write attempts per setting: declared permitted 10 self-verified records, inference permitted zero self-verified records. These checks do not measure whether real agents use warnings correctly.

## Reproduce and run actual models

From the complete source checkout, install the normal dependencies (`uv sync --locked --extra dense`). For the synthetic retrieval/risk checks:

```sh
PYTHONPATH=. .venv/bin/python benchmarks/coding_lab.py retrieval
PYTHONPATH=. .venv/bin/python benchmarks/coding_lab.py risks
```

The full corpus plan has ten named *slots* (`model-01` … `model-10`), 100 cases, ten repetitions, eight arms: 80,000 trials. Slots are not real models until configured. Begin with a pilot (one variant per family, one repetition) before the full plan; this is 800 trials with ten model slots. Do not present pilot results as independent confirmatory results. The user supplies and pins actual model names, versions, endpoint, quantization, profile and inference configuration. Set consistent decoding parameters and environment across arms for each model. The local model API must support tool calls for MCP arms. No API credentials belong in the config file or repository.

```sh
PYTHONPATH=. .venv/bin/python benchmarks/coding_lab.py prepare pilot \
  $(printf -- ' --model model-%02d' $(seq 1 10)) --repeats 1 --pilot
```

Use `--repeats 10` without `--pilot` for the full design. The manifest order is randomized using a fixed seed. The oracle is in a separate directory and is never transmitted to the model. The runner reads reviewed synthetic memories into a disposable scope; this deliberately isolates retrieval rather than evaluating long-session memory creation. It exposes read-only tool calls via a direct Python adapter, not the actual Codex or Claude client. Native arm means complete synthetic history without Vec2context, not a native client's proprietary compaction. Evidence/write protection have dedicated deterministic risk tests; read-only coding arms do not exercise model writes or changing anchors. Do not interpret their differences as measured write-guard effects.

Example config for one slot (replace the placeholder with a real endpoint model name):

```json
{"model-01":{"model":"REPLACE_WITH_PINNED_MODEL","endpoint":"http://127.0.0.1:11434/v1/chat/completions","profile":"compact","temperature":0.2,"max_tokens":1024}}
```

The runner makes actual provider requests only when explicitly invoked. HTTPS remote endpoints require `--allow-remote`; only synthetic fixture data is used. API keys may be supplied in `VEC_BENCH_API_KEY` or a named environment variable (`key_env`). It limits new trials explicitly, resumes from existing unique trial records, and stores generated solutions separately. No provider requests were made during this phase.

Install and configure a trusted rootless Podman environment or isolated VM, and preinstall a reviewed Python image, pinned by digest. The evaluator intentionally never runs generated code on the host. The container is not a proof of perfect isolation; do not run untrusted generated code on a sensitive host. Docker/Podman were unavailable for integration testing in the development environment. Do not execute the saved `.solutions` files outside the grader.

```sh
PYTHONPATH=. .venv/bin/python benchmarks/coding_runner.py pilot models.json results.jsonl \
  --engine podman --image YOUR_PINNED_PYTHON_IMAGE --limit 1
```

Once a smoke trial works, increase `--limit` explicitly according to available resources. Run one writer per output file. Do not mix models/configs between resumed invocations; save the model configuration and versions separately. Once every planned trial has a recorded result:

```sh
PYTHONPATH=. .venv/bin/python benchmarks/agent_matrix.py score pilot/design.jsonl results.jsonl
```

The scorer requires all trials, including failures. The runner records only provider-reported token usage, or null if unknown. The grader checks expected return values independently; no oracle is supplied to the model. API usage excludes unrelated agent/shell workloads, and generation timing does not include grading. The tasks are small Python functions, not full vibe-coding projects. Further confirmation requires independently authored multi-session projects, real client integration, small and large models, native sqlite-vec/E5, and comparisons with other memory systems.

## Gate for eventual feature removal

Do not remove a feature because of its synthetic latency or token cost alone. First test on independent tasks, separate small/large models, and report paired task success differences, failures, input/output tokens, cache usage, latency and security regressions. Treat variants from the same family as correlated. Require a predeclared noninferiority margin, uncertainty estimates over task families and multiple independent workloads before promoting a Core candidate. Any security regression blocks promotion. Keep the experimental code if results are uncertain.

### Optional rootless Arch grader

On a trusted disposable Arch/CachyOS machine with unprivileged user namespaces,
Bubblewrap and the distribution Python installed, use `--engine bwrap` and omit
`--image`. Run a single trial first. This binds the system interpreter and
`/usr/lib` read-only. It shares the kernel. Treat all files under that library
directory as visible to generated code. Use a dedicated VM for sensitive
hosts. The grader clears the environment, isolates network and PID namespaces,
disables nested user namespaces and limits CPU time, address space, files and
processes. Record the system Python and Bubblewrap versions with each run.
No installation or change to OS policies is performed. The runner stops before
generation if its preflight fails.

### Additional controls and local readers

For a separate paired pilot use
`PYTHONPATH=. python benchmarks/coding_lab.py prepare contrast --model slot --pilot --repeats 1 --arm empty --arm core --arm focus`.
Use the same runner and scorer with the new directory. The eight default arms
remain unchanged. `empty` supplies no history and no tools, `core` supplies the
Core policy, and `focus` enables intent expansion in Lab. Keep a fixed model
and profile. A separate run can have different cache state or machine load.
The p95/p99 estimates use nearest rank, so ten samples report the maximum
for both. Duration includes provider requests and excludes container grading.

For a three-arm lookup pilot with a local Ollama installation, run
`PYTHONPATH=. python benchmarks/local_reader.py NEW_DIRECTORY INSTALLED_LOCAL_TAG`.
Keep the directory private outside the checkout. Verify that the model is
local before invocation. Requests use loopback, no API key, a single message,
no tools, temperature zero, seed 2026, a 64-token limit and thinking disabled.
This tests exact extraction from synthetic context with distractors. The
`none` arm is instructed to use only the supplied evidence, so positive
accuracy in that arm is not a measure of general model ability. Input and
output counts come directly from Ollama. Cache counts are unavailable.

Add `--arm host_only` to isolate the tool catalog. It applies the same Core
retrieval policy and JSON envelope without advertising or accepting model
tool calls. Compare it with `--arm core` on the same cases. This exploratory
control was added after observing low tool use in the Qwen pilot.

### Matched local coding controls

To use the same native Ollama protocol as the lookup reader, prepare the
three no-tool arms per installed model. Choose a new private output directory
and replace the model placeholder in the configuration with a verified
local tag. This mode uses loopback only, ignores API keys, disables thinking
and fixes the generation seed to 2026. It records prompt and output token
counts as reported, leaving cache usage unknown. Tool-enabled arms require
the existing compatible endpoint.

```bash
export PYTHONPATH=.
private="$(mktemp -d)"
python benchmarks/coding_lab.py prepare "$private/tasks" --model slot \
  --pilot --repeats 1 --arm empty --arm native --arm host_only
printf '%s\n' '{"slot":{"model":"INSTALLED_LOCAL_TAG","profile":"compact","local_reader":true,"temperature":0,"max_tokens":192}}' > "$private/model.json"
python benchmarks/coding_runner.py "$private/tasks" "$private/model.json" \
  "$private/results.jsonl" --limit 30 --engine bwrap
python benchmarks/agent_matrix.py score "$private/tasks/design.jsonl" "$private/results.jsonl"
```

The pilot uses variant 00 in each family. Its relevant decisions appear
first in the history. The full study rotates history and varies values.
Keep protocol versions separate when analyzing results.
