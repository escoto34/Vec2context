# Vec2context

Local project memory for Codex, Claude Code and other STDIO MCP clients. Runs on Linux CPU. From a fresh source checkout with uv installed, run the following commands.

```bash
./scripts/install.sh
source .venv/bin/activate
export VEC_PROJECT=my-project
vec2context memory_store '{"title":"Offline cache","content":"Use WAL for the offline catalog.","source":"ADR-4#sync","evidence":["offline test passed"],"validation":"verified"}'
vec2context context_retrieve '{"query":"offline catalog","budget":400}'
vec2context serve
```

Use the final command as a client subprocess. See [client setup](INTEGRATIONS.md) and the [Google Antigravity guide](ANTIGRAVITY.md). The vault is under VEC_HOME or ~/.local/share/vec2context, keyed by Linux UID and VEC_PROJECT or working directory. Give each project a unique scope. Keep it out of Git. Read [security](SECURITY.md) before connecting clients. For private JSON use a dash as the second argument and feed stdin. The CLI returns the same structured result as MCP. Always inspect ok.

Markdown files hold stable IDs, current facts and past versions. SQLite is disposable. Use memory_reindex to rebuild. context_retrieve without a query returns prioritized critical notes and checkpoints. memory_search finds short cards. Use memory_get with id for the body and memory_evidence for provenance and optional version. Budget estimates apply to cards. Keep binding rules in client instructions. The server checks explicit candidates only. Level 0 is critical, 1 working state, 2 durable knowledge, 3 episodes and 4 procedures. Avoid large documents and link related notes by ID.

Use memory_update with full fields, id and current version. memory_conflicts flags title collisions and conflicting port, timeout, retention, cache, compression or TLS settings in English and Spanish. Include the component and property in the title and the environment in the first sentence. Review flagged evidence manually. memory_consolidate lists review candidates or merges a reviewed primary update and secondary ID with secondary_version. memory_delete removes a record. memory_export creates a private snapshot. For memory_import supply its backup ID in the same empty scope. Use --confirm locally after review or --grant to allow a single matching call within 120 seconds. Never let an agent self-authorize.

Only active records are available via memory_get and eligible for merging. Use memory_evidence with an ID and optionally a version or a timezone-aware ISO-8601 at value for historical review. Editing an inactive record requires an explicit status. Set status to active with fresh approval to reactivate it.

skill_discover groups verified tagged records. Use vec-distill to generalize two sources into name, description, procedure and ids for skill_generate. Replay examples before skill_approve. skill_validate checks structure and sources only. Approve a previous version to roll back. Publication stays inside the private vault. Review bundled skills before copying selected folders to .agents/skills or .claude/skills.

Stop older clients before upgrading from 0.1. Run memory_stats with the same project and model variables to migrate SQLite. E5 automatically reindexes long notes using overlapping windows, which may take minutes. Default vectors use signed lexical hashing. To enable multilingual CPU embeddings run ./scripts/install.sh dense and python benchmarks/fetch.py e5 ~/.cache/vec-e5 then set VEC_E5_DIR to the absolute model directory in every launcher. See [benchmarks](BENCHMARKS.md) for tradeoffs and measured limits. Index reconciliation and exact cosine search scale linearly. Run uv sync --locked --extra dense followed by .venv/bin/pytest and .venv/bin/ruff check . for development. The E5 test needs the model directory. Run scripts/uninstall.sh to remove an installer-created environment. It preserves user data and client settings.

Adaptive context assembly is opt-in. See [ADAPTIVE_CONTEXT.md](ADAPTIVE_CONTEXT.md) for privacy, budgets, host integration and the experimental coding arm.

### Optional validity intervals

For L0–L3 records, the CLI and standard or advanced MCP profiles accept
`valid_from` (inclusive) and `valid_until` (exclusive) with seconds and an
explicit UTC offset. Omitted bounds survive updates. Explicit null removes
a bound. Historical review via `memory_evidence` remains available. Upgrade
all readers before use and retain a pre-upgrade backup for downgrade.

### Semantic scopes, review queue and Lab reassessment

- **Optional semantic `scope` on L0–L3 records:** lets general rules and specific exceptions (`env=prod`, `env=dev`, `component=frontend`, `version=2.x`, etc.) coexist without false contradictions. Reserved isolation keys (`project`, `user`, `uid`) are rejected.
- **Read-only consolidation queue (`vec2context review-queue`):** surfaces contradictions, redundancies, episodic clusters, failure patterns and compatible scope exceptions while preventing repeated inferences from auto-verifying.
- **Typed configuration registry (`vec2context/settings.py`):** integrated with `vec2context doctor` without exposing private paths.

See [REVIEW_IMPLEMENTATION_MATRIX.md](REVIEW_IMPLEMENTATION_MATRIX.md), [AUDIT_LAB_FINAL.md](AUDIT_LAB_FINAL.md) and [CORE_PROMOTION.md](CORE_PROMOTION.md).

### Review follow-up

Use `VEC_CODE_TERMS=1` to test identifier expansion in Lab. Python hosts can
set `success_options=dict(context_format="toon")` explicitly. The default is
JSON regardless of model family. Keep empty `<id>.deleted` files when syncing
vaults. They suppress stale copies and checkpoint retries. An authorized
backup restore can clear matching markers. These markers are local and are
not exported with the JSON snapshot. Upgrade all readers before sharing.

### Remaining budget

In an active budget session, standard and advanced clients may pass
`include_remaining: true` to `context_retrieve` and `context_resume`.
The optional `remaining_estimate` accounts for the response and reserve.
It is omitted if it would displace data. Use `context_budget_status` for
the recommended action. The compact profile is unchanged.
