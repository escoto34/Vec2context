# Context telemetry bridge (phase 6)

## What is implemented

Optional observation-only file bridge for Claude Code statusLine JSON and Codex
App Server `thread/tokenUsage/updated` notifications. No transcripts, summaries,
user messages, credentials, session-file access, network calls, or new production
dependencies. The parser uses only numeric usage fields and checks the explicitly
selected session/thread ID. The file contains an ID, monotonic timestamp,
availability flag, capacity and used count; it is not a memory or backup.

References checked 2026-12-14:

- https://code.claude.com/docs/en/statusline (context window fields)
- https://code.claude.com/docs/en/cli-reference (`--session-id`)
- https://code.claude.com/docs/en/hooks (PreCompact and PostCompact)
- https://developers.openai.com/codex/app-server/ (notification protocol)
- https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/src/protocol/v2/thread.rs (usage schema)

Claude's percentage can refer to an auto-compact threshold rather than the full
window. Use the reported `context_window_size`, sum fresh/cache-created/cache-read
input and output, and take the larger value if combined totals disagree. Null or
all-zero per-request usage is unavailable, not evidence of empty context. Codex
uses `tokenUsage.last`, not cumulative lifetime `total`, and does not add cached
input or reasoning output twice. These figures describe the last API response,
not a synchronous measurement of every future token in a live request. Counts
above capacity saturate to full; invalid values are rejected.

## Policy and limitations

Both publisher and MCP process must be explicitly configured with
`VEC_TELEMETRY_FILE` (absolute filename in a dedicated private directory, mode
0700, owned by current UID) and `VEC_TELEMETRY_SESSION` (exact session/thread
ID). Use a different file for each concurrent session, outside the project,
and don't repurpose a memory/lock/credential path. Publishers atomically replace
0600 snapshots. Readers reject symlinks, FIFOs, public or foreign files, invalid
reports, reports from another session and timestamps older than 120 seconds or
in the future. Same-UID processes are trusted; this is not a hostile same-user
security boundary. An event's delivery timestamp is not proof of when its usage
was measured; never replay buffered events as current measurements.

When enabled, missing or expired telemetry suspends content reads, even during
startup before the first API response; writes remain available. With neither
settings the existing per-call behavior is unchanged (an incomplete configuration
is an error). A passive report can only increase the used high-water mark or
shrink capacity. It never clears accounted tool output, dedup hashes or the
compaction epoch. This can deliberately overcount and stop retrieval early, even
if real usage has fallen. Only a trusted, revision-checked `context_budget_sync`
with a causally fresh sample can rebase accounting; `compacted=true` requires
confirmed success and a post-compact measurement. A PreCompact hook is not that
confirmation. A PostCompact hook alone lacks fresh numeric usage and must not
release budget. If a file observation races an explicit sync, obtain a new
status/revision and measure again; never blindly retry stale samples. A bare
CLI invocation cannot reset an already-running MCP process. Restart only when
appropriate for the host and with a fresh measurement; never use restart to
circumvent a full context. No automatic compaction or automatic checkpoint capture.

A process-local manager still cannot account for other tools, statusline events
may be delayed, and multiple MCP processes cannot share cumulative accounting.
One MCP server per model session remains required. The bridge is conservative,
not an exact hard limit on client context or a substitute for native compaction.
The existing opt-in hooks are not automatically installed or modified by this
patch. If telemetry environment is inherited by their one-shot subprocesses,
only the passive limit applies there, not the persistent server's accumulated
accounting. Do not use the one-shot hooks as a way to evade the server budget.

## Claude Code setup (Linux, opt-in)

Use an installed Vec2context environment and an already configured MCP server.
In Bash, for a **new** session:

```bash
export VEC_TELEMETRY_SESSION="$(python -c 'import uuid; print(uuid.uuid4())')"
VEC_TELEMETRY_DIR="$(mktemp -d)"
chmod 700 "$VEC_TELEMETRY_DIR"
export VEC_TELEMETRY_FILE="$VEC_TELEMETRY_DIR/usage.json"
```

Use the same environment for the status line and the MCP server. If the client
filters inherited environment, explicitly provide both variables in that MCP
server's `env` and in the status-line command's environment. Keep your existing
VEC_PROJECT and VEC_HOME. Add or merge the following statusLine setting into a
reviewed session settings file (replace the absolute path; preserve an existing
status line by composing scripts rather than overwriting it without review):

```json
{"statusLine":{"type":"command","command":"/absolute/path/.venv/bin/python -m vec2context.telemetry claude"}}
```

Then `claude --session-id "$VEC_TELEMETRY_SESSION" --settings /absolute/path/to/settings.json`.
The command prints only a brief numeric indicator. The normal client may show
no memory at startup until valid telemetry arrives. Do not claim live validation:
this exact setup was not run in a real Claude Code process in the development
container. To disable, remove both variables and the status line integration,
restart the MCP process and remove the dedicated temporary telemetry directory
only after closing the session. Do not remove the Markdown vault.

## Codex App Server host

The stock Codex CLI does not automatically forward these events to arbitrary MCP
servers. A custom App Server host can use the following adapter on each **fresh**
notification of the explicitly bound thread, with the same private path and
session ID passed to the persistent MCP server:

```python
from vec2context.telemetry import codex_sample, publish

# Inside the custom host's live notification handler:
if (event.get("method") == "thread/tokenUsage/updated"
        and event["params"]["threadId"] == thread_id):
    publish(private_path, thread_id, codex_sample(event, thread_id))
```

For a real host-controlled compaction, use the existing `BudgetClient` protocol
on the same MCP process after confirmed success and fresh measurement. No CLI
or App Server executable was available for a real-client run here. No automatic
integration with Codex TUI is claimed.

## Validation and reproducibility

Local run: `PYTHONPATH=.:/tmp/vec-local python -m pytest -q -k 'not test_stdio'`
used a test-only external NumPy stand-in for sqlite-vec, real SQLite/FTS5 and
Pydantic. 124 passed, 2 E5 skipped, 1 MCP STDIO deselected. The 19 new telemetry
cases include parsing cache counts and lifetime vs current counts, session
isolation, zero/null, malformed counts, stale/future samples, private file mode,
FIFO and symlink rejection, fail-closed lookup without vault opening, passive
high-water monotonicity, explicit postcompact sync and a real subprocess publisher
with synthetic input. The substitute is not in the patch. Native installs still
failed DNS resolution; Ruff, E5 and real clients are not validated.

In the actual environment use `uv sync --locked --extra dense`, then
`.venv/bin/ruff check .` and `.venv/bin/pytest -q`.
`PYTHONPATH=. .venv/bin/python benchmarks/telemetry.py` benchmarks a budget-zero
fast path without a vault and the configured telemetry path (300 calls per
condition, 100 atomic writes). Median / p95 ms in this run:

| Operation | p50 | p95 |
|---|---:|---:|
| Budget zero, bridge disabled | 0.01961 | 0.02459 |
| Budget zero, bridge enabled | 0.05542 | 0.14904 |
| Read numeric snapshot | 0.01062 | 0.01373 |
| Write atomic snapshot | 0.83731 | 3.45941 |
| Full context, suspended lookup | 0.04190 | 0.12707 |

No live model-token savings, LLM quality or native vector timings are measured
by this microbenchmark. Status-line subprocess startup is excluded. Current
remote main remains at 47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e;
GitHub branch creation returned HTTP 403 again. Local patch is not published.

### Optional output reserve

Set `VEC_DYNAMIC_RESERVE=1` for the publisher to include the last numeric output
count. The manager reserves at least its normal amount and targets 125% of
the largest observed reply since a confirmed compaction, capped at half the
window. A host's explicit reserve takes precedence. Codex reasoning tokens
are already included in the reported output total. This heuristic can stop
retrieval early. Unset it and restart both processes with a fresh telemetry
file to return to baseline.

The isolated `examples/check_clients.py` probe starts an ephemeral Codex
thread and calls `context_retrieve` through App Server with synthetic last-use
counts 1, 8192, 15800 and 16384 in a 16384 window. A null/zero sample from a
client is unavailable. A trusted synchronous host can report zero explicitly.
The probe does not request generation or compaction.

### Local gateway ceiling

The client can report a much larger capacity than the backend actually
allocates. In a live Claude Code session with Ollama the status line reported
2905/1000000 while the server allocated 4096. Set `VEC_CONTEXT_CEILING=4096`
for that configuration, using the real engine limit. Set it on the MCP server,
publisher and hooks. The smaller capacity wins. Passive counts saturate at
that ceiling. An explicit sync above it fails, so the host must correct its
measurement. This option does not activate telemetry by itself. Keep the
operator-defined ceiling current when changing models or inference settings.

For a disposable live Codex check, run
`python examples/check_clients.py --ollama LOCAL_TAG --window ACTUAL_CAPACITY`
with both clients installed and a local tool-capable Ollama model. This
explicitly starts a synthetic turn on loopback and checks whether the MCP
budget matches the numeric App Server event. Use only preinstalled local
models. A short context can be completely occupied by client instructions.
The default check continues to use synthetic counts without generation.

## Resynchronization during a passive telemetry gap

When the configured feed is missing or stale, `context_budget_status` and
`context_budget_sync` can still succeed with `telemetry_available: false`.
An active manager exposes the current revision but returns zero usable room
and `stop_retrieval`. A trusted host can submit an actual new measurement
under the existing revision and compaction rules. Content reads stay blocked
until an acceptable passive observation arrives. A successful control call
alone never authorizes retrieval. With no passive feed configured the new
field is absent.
