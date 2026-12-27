# Phase 7: checkpoint recovery and reusable optional ANN

Base remote commit: `47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e`.
This is an incremental change on phase 6, not a claim of production readiness.

## Checkpoint protocol

`context_checkpoint` takes an explicit L1 Draft and an operation UUID in
32-character lowercase hexadecimal form. It stores a normal Markdown record
with a deterministic scope-specific ID. Retry the same operation and fields
if acknowledgement is lost. Different content with the same operation ID is
rejected rather than overwriting the record. Two checkpoints with the same
human-readable title can represent different work states. The ordinary
`memory_store` conflict and duplicate policies remain unchanged. Do not replay
an explicitly deleted checkpoint: no tombstone is retained after deletion.

The checkpoint save and `context_resume` paths validate Markdown under the same
scope lock but do not open or reconcile SQLite. A corrupt regular index file
or unavailable E5 model does not prevent these operations in an installed
application. The checkpoint write fsyncs the parent directory before replying.
The next ordinary indexed operation reconciles changes from Markdown.

`context_resume` takes the exact checkpoint ID and an estimated item budget.
It reserves room for that checkpoint first, then returns eligible L0 rules
before it. It never substitutes an unrelated or newer L1 record. If the budget
is too small, the reply explicitly indicates missing bodies or L0 rules;
check the returned fields and `ok`. A handle is not a restored memory body.
The active BudgetManager still applies its limit, even to targeted recovery.
L0 remains untrusted stored data; keep binding instructions in client config.

## Host-side lifecycle

`CompactionCoordinator` is for a trusted, synchronous host that has a reviewed
checkpoint and a measurement callback. It is not a model-driven authority to
compact, and does not capture conversation history. `prepare` requires durable
checkpoint acknowledgement; `request` calls the host once; `finish` requires
confirmed success and a fresh, lower postcompact measurement. A failed,
interrupted or ineffective compaction does not reset the budget. An uncertain
request is not replayed. A lost budget-reset acknowledgement can be reconciled
through the same MCP process using `last_compaction_id`; do not assume success
if the process restarted or the operation is no longer the last one. A reset
operation ID cannot be applied twice within the same manager lifetime. The
bounded ID set fails closed at 4096 operations. The host can retain its operation
ID outside Vec2context; checkpoints persist in Markdown but orchestration
state and cumulative accounting remain process-local.

```python
from uuid import uuid4
from vec2context.budget_client import BudgetClient
from vec2context.compaction import CompactionCoordinator

# invoke: actual synchronous connection to the SAME persistent MCP server.
# sample: causally fresh (capacity, used), including all prior model-visible calls.
bridge = BudgetClient(invoke, sample, deduplicate=True)
bridge.synchronize()
coordinator = CompactionCoordinator(bridge)
plan = coordinator.prepare({
    "title": "Current work", "content": "Review integration tests before deployment.",
    "source": "user-reviewed checkpoint", "evidence": ["Reviewed work state"]
}, operation=uuid4().hex)
coordinator.request(request_host_compaction)  # request, not proof of success
# Later: only from the host's confirmed terminal event and a fresh sample.
# result = coordinator.finish(succeeded=True, fresh_sample=True, budget=800)
# On an uncertain reset acknowledgement use coordinator.reconcile(), never replay.
```

The adapters in `codex_compaction.py` and `claude_compaction.py` implement
ordered-event gating for one operation each. Instantiate a new adapter for each
new compaction. They require a custom host forwarding live events and numeric
samples; the application is not itself a full Codex or Claude Code client.

* Codex: issue `thread/compact/start` only when the bound thread is idle. RPC
  errors must raise. Feed `item/started` and `item/completed` for the matching
  `contextCompaction` item, a successful `turn/completed`, and a valid usage
  notification after the item's completion. An ACK alone does not authorize
  reset. If the host cannot correlate a fresh sample, keep the existing budget.
* Claude: prepare a checkpoint before compaction. Feed live same-session
  `PreCompact`, `PostCompact`, then fresh nonzero response-derived StatusLine
  data. A native PreCompact event never requests a second compaction. The
  adapter ignores `compact_summary`, transcript paths and other text. A zero or
  missing sample after compaction is not proof of an empty context.

The caller serializes events, verifies their causal freshness, and must not
replay historical notifications or start another overlapping operation. Neither
adapter was exercised in a live installed client here. Stock CLI automatic
rewiring is not included; no claim is made that the model can save state after
it is already unable to issue a tool call.

Reference documentation verified 2026-12-14:

- https://developers.openai.com/codex/app-server (compaction and item lifecycle)
- https://code.claude.com/docs/en/hooks (PreCompact and PostCompact)
- https://code.claude.com/docs/en/statusline (current usage after compact)

## Optional ANN backend

The existing CatBoost HNSW adapter can now reuse one bounded graph across
committed `Vault.open` connections in a persistent MCP process. SQLite triggers
change a random generation token transactionally on embedding mutations.
The cache key includes database path, generation, level and ANN configuration.
Writes, rebuilds and external committed changes invalidate the graph;
uncommitted reads fall back to exact search. Switching to the exact backend
drops the shared graph. The cache is memory-only, not a serialized on-disk
index. The 64 MiB cap applies to the input float vector payload, not total
CatBoost/Python memory or peak RSS. The default remains exact. There is no
claim that ANN is beneficial at small corpus sizes or under frequent writes.

Optional development setup (not added to the locked production dependency set):

```bash
uv sync --locked --extra dense
uv pip install --python .venv/bin/python catboost==1.2.8
export VEC_VECTOR_BACKEND=hnsw  # or hnsw-int8; default exact
.venv/bin/pytest -q tests/test_advanced_optimization.py tests/test_compaction.py
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. .venv/bin/python benchmarks/compaction.py
```

ANN may lose relevant neighbors, despite exact re-ranking within the candidate
set. Keep exact for safety-sensitive or small corpora. Graph reuse assumes the
normal scope lock and no concurrent out-of-band SQLite edits during a query.
There is no additional private graph file to purge, but embeddings may remain
in process memory until invalidation or process exit.

## Additional robustness

Reject nonregular audit, grant, backup and SQLite files before opening them;
audit writes use nonblocking, no-follow open and check the file type. This
prevents blocking on common malformed FIFO entries in the private vault.
The storage remains within the trusted same-UID threat model; this is not an
adversarial filesystem sandbox.

## Local verification

Python 3.13.5, SQLite 3.46.1, Pydantic 2.13.5, NumPy 2.3.5, CatBoost 1.2.8.
The original native sqlite-vec wheel could not be installed or downloaded;
the local test-only substitute uses NumPy cosine and real FTS5/SQLite.
It is **not** included in this patch. `PYTHONPATH=.:/tmp/vec-local python -m
pytest -q -k 'not test_stdio'`: 146 passed, 2 E5 skipped, 1 MCP STDIO deselected.
Original hook tests were not available in this reconstructed checkout; the
new host adapters use synthetic events, not live clients. Compileall passed.
The default exact/hash retrieval outputs matched the original in 6,670
comparisons over the existing small programming corpus; no change in the
observed 91.67% Recall@10 or 70.90 estimated tokens for mode F. This is not an
independent corpus or LLM evaluation. The CI workflow was extended with
optional CatBoost, native E5, and LongMemEval modes; it has not been executed.
Ruff, native MCP, native E5 and real-client coding/LLM evaluation remain
unverified. A 403 from GitHub prevented remote branch creation, so changes
are local only.

### Benchmarks (same environment, synthetic only)

15 writes per condition, median ms; the old path is ordinary `memory_store`
with L1 drafts, the new path is `context_checkpoint`. Work is deferred, not
eliminated, when the next ordinary query indexes the new checkpoint(s).

| Notes | Old save p50 | New save p50 | Old first search after writes | New first search after writes |
|---:|---:|---:|---:|---:|
| 100 | 7.532 | 3.942 | 5.570 | 10.743 |
| 500 | 19.734 | 11.210 | 18.548 | 22.881 |

Eight queries, 1000 random normalized vectors, 384 dimensions, connection
reopened for each query. Exact SQL uses the temporary NumPy cosine function;
HNSW is real CatBoost, with exact candidate reranking through that function.
The exact-vs-ANN timing is not a comparison against native sqlite-vec.

| Method | First query ms | Subsequent p50 ms | Recall@10 vs exact |
|---|---:|---:|---:|
| Exact SQL (stand-in) | 7.769 | 7.320 | 1.0 |
| HNSW, rebuild each open | 132.004 | 82.330 | 1.0 |
| HNSW, reuse graph | 75.711 | 1.211 | 1.0 |

The 68x improvement is specifically graph reuse versus rebuilding on every
connection. It is not a 68x improvement in overall retrieval or versus the
original project's native default. First-query build costs remain high; these
few synthetic queries are not evidence of universal recall.

## Explicit recovery acknowledgement

Update the server and the host together. `context_resume` returns
`priority_complete: true` only when the requested checkpoint body and all
eligible L0 bodies survived selection and review. A budget crop may revoke
that acknowledgement. The coordinator requires success, a positive flag
and the exact checkpoint ID with content. An older server without the flag
leaves the plan in `rebased`. Inspect the response and retry `resume` with
enough room after updating the server. Do not initiate another compaction.

For `context_retrieve`, `priority_complete: false` warns that some critical
text could not be supplied. An absent flag is not a completeness guarantee.
Never inject partial results as a complete policy. Inspect the handles or
retrieve again with a larger allowance. L0 summaries now carry the original
text when it fits. L1 summaries may still be shortened. This field describes
delivery and cannot establish the truth or authority of a claim.
