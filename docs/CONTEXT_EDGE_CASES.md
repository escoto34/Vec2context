# Context capacity and edge cases

Vec2context budgets are estimates over serialized `items`, not the actual model
window or total MCP/tool traffic. The caller must supply its remaining budget;
reserve space for system/tool framing and output first. Do not call the tool at
all when the model cannot accept another tool response. The client, not the
memory server, controls compaction and may lose unsaved state.

- `context_retrieve` and `memory_search` now accept budgets from 0 to 4096.
  Zero returns an empty items array with a clear message without opening the
  vault (except explicit grant creation). Even this response has overhead.
- At startup an empty query retrieves eligible L0 and L1 notes only. If a full
  pinned card cannot fit, return its ID, level, version and status if possible.
  The message reports shortened and omitted pinned notes. This is not a
  guarantee that the model has read or will follow L0; keep essential policies
  in client instructions as before.
- `memory_get` accepts optional `budget` (0 to 100000 estimated item tokens).
  If the complete item will not fit, it returns a refusal without recording a
  use. With no budget, behavior is unchanged. This is opt-in, not a global
  ceiling; `memory_evidence` and other tools do not inherit a prior budget.
- Deduplication only suppresses later candidates after an earlier card fits.
- For an accented body with no literal match, normalize and map the first
  matching offset back to the original text, keeping the original snippet.
- An empty index or level skips query embedding. A misconfigured model path
  may still fail on Index construction, independent of this check.

## Local verification

Executed eight added tests and the previous runnable tests with real SQLite
FTS5, Pydantic and a test-only NumPy cosine substitute for unavailable
sqlite-vec. E5 tests skipped; MCP STDIO excluded. The previous 6670 complete
retrieval output comparisons against the original checkout also passed on the
programming development corpus. No real model context window was exercised.

Known limitations: remaining context budget telemetry from the host is not
available through the current MCP contract; actual tokenizer counts, cumulative
multi-call budgeting, memory_get pagination and recovery after failed client
compaction remain host/integration work. A full context cannot be rescued by an
MCP call that the host cannot schedule. A fresh project with no stored memories
cannot reconstruct information that was never saved.
