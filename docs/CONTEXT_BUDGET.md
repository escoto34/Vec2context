# Context Budget Manager (phase 5)

Opt-in process-local MCP accounting. Markdown remains authoritative. No model,
network, new dependency, transcript, or automatic conversation capture is used.
The host must supply genuine window telemetry; the agent must not guess it.

## Interface

`context_budget_sync` accepts `capacity`, `used`, `reserve` (default 4096),
`revision` (null/0 on initial synchronization), `compacted` (default false)
and `deduplicate` (default false). Use `context_budget_status` to inspect
`budget_state` and its revision. The next report must use the current revision
and a fresh occupancy sample covering previous tool responses. A revision
changes on each managed call, including errors and status calls. A stale or
unchanged report cannot replenish the budget. The `compacted` flag is an explicit
host assertion of completed compaction (or a model-window change), not a command
that performs it. Never set it merely because PreCompact fired. A successful
compaction increments the epoch and clears the optional duplicate hashes.

The manager lives in the STDIO server process. Run one process for each model
session/scope. One-shot CLI invocations cannot share this RAM state. Without
telemetry the legacy per-call behavior is unchanged. Scope changes reset state;
restart the server to reset it deliberately. It is not an access-control system:
a trusted host supplies numeric telemetry, and inaccurate reports can defeat
accounting. Existing confirmation requirements are unchanged.

Remaining = max(0, capacity - reported_used - reserve - accounted).
The accounting unit is a deliberately conservative UTF-8 JSON byte count plus
128 units per result, NOT an actual tokenizer measurement. 384 units of
headroom are reserved for response packaging. The existing per-item budget
uses ceil(bytes / 3); managed retrieval converts remaining units to that scale.
At 70% effective occupancy the per-call item budget is capped at 512, at 85%
it is capped at 256, at 95% or inadequate headroom retrieval stops. Explicit
smaller budgets continue to apply. The policy includes accounted responses since
the last telemetry sample. Read-only memory lists and historical evidence are
bounded as well. Mutating operations still work, including reviewed checkpoints.
Their acknowledgments, status and error replies consume context and cannot be
forced to fit if the host has literally no room. The host must stop scheduling
calls at exhaustion; the server does not remove already injected context.
Other tools, prompts, code, reasoning and host-side formatting are not measured
by this manager and must be included in fresh host telemetry and the reserve.

Optional deduplication suppresses only identical non-L0 search result cards in
an epoch; it does not suppress explicit `memory_get`. `repeat: true` bypasses
suppression. Filtering is after ranking, so a repeated result can consume a
candidate slot; disable dedup if completeness is more important. At most 4096
hashes are kept, with no raw content in the dedup set. Stale records must still
be checked against code and evidence.

## Host integration

`vec2context.budget_client.BudgetClient` is a synchronous adapter for a host
that can provide `invoke(tool, args)` on the SAME MCP server process and
`sample() -> (capacity, used)` from its actual telemetry. It is not a plugin
for a particular client, and does not install itself into Codex/Claude Code.
For async MCP clients adapt the same protocol to the native async API.

Before a host-triggered compaction, an explicitly reviewed L1 Draft may be
saved using `before_compaction(draft)`; check `ok` before continuing. A conflicting
checkpoint must be reviewed/updated using the existing version and confirmation
rules. No checkpoint is created if none is supplied. `after_compaction` resets
only after the host reports success and samples fresh telemetry. Recover L0/L1
using `context_retrieve` with an empty query after compaction; use the current
user goal for semantic retrieval. An unsaved decision cannot be reconstructed.
The existing PreCompact/PostCompact hooks do not have a shared MCP process or
verified occupancy telemetry, so no false auto-reset was added. Use the host
bridge or a future native client adapter; ordinary hooks remain unchanged.

## Reproduce

`uv sync --locked --extra dense`, then `.venv/bin/ruff check .` and
`.venv/bin/pytest -q`. `PYTHONPATH=. .venv/bin/python benchmarks/context_budget.py`
runs 100 identical synthetic retrieval calls per condition. The benchmark
counts serialized item-token estimates and full response accounting units;
these are not actual LLM tokens, total cost or generative accuracy. A full
context test invokes the server directly (a real model might not be able to
schedule such calls). The benchmark does not claim savings on varied queries.

For opt-in passive telemetry from Claude Code statusLine or a custom Codex App
Server host, see [CONTEXT_TELEMETRY.md](CONTEXT_TELEMETRY.md). It deliberately
never treats a delayed occupancy decrease as confirmed compaction.
