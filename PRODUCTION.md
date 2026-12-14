# Production guide / Guía de producción

## Stable configuration

Linux, CPU, Python 3.12 via uv. Use a private, local filesystem and the exact
hash vector backend (default). For initial adoption use the standard MCP profile
and core policy; keep HNSW, INT8, graph depth, E5 and telemetry optional until
validated with your workload. The default environment remains backward compatible.
Never store credentials or use a project directory as VEC_HOME.

```bash
./scripts/install.sh
export VEC_PROJECT="$(pwd -P)"
export VEC_MCP_PROFILE=standard
export VEC_CONTEXT_POLICY=core
export VEC_VECTOR_BACKEND=exact
.venv/bin/vec2context memory_stats
```

Set these environment variables in the client launcher, not in tool arguments.
For small models use compact. Use advanced only when its additional tools are
needed. The core policy labels model-originated writes as inference and warns
about stale bound evidence. It does not guarantee factual correctness.

To allow retrieval but prevent model writes, set VEC_MCP_READ_ONLY=1 in both
MCP and hook launchers. Reads do not increment note counters in this mode.
SQLite may still be rebuilt or written as a derived index. This is a logical
tool policy, not an OS sandbox; a shell with the same UID can bypass it.
Keep host telemetry control disabled unless a trusted proxy manages it.

## Backup and recovery

Stop clients before copying a vault or changing its environment. Back up the
private directory, including Markdown, evidence metadata and audit records,
to encrypted storage with restrictive permissions. The JSON export contains
records and their history, not all sidecar metadata or published skills.

```bash
.venv/bin/vec2context memory_export --confirm
.venv/bin/vec2context memory_reindex
```

Reindex regenerates derived SQLite. Do not delete Markdown to repair an index.
Import only into an empty vault with the same UID and project identity, after
reviewing the JSON. Use the returned backup ID with memory_import and --confirm.
JSON snapshots are limited to 64 MiB; for larger vaults use an offline directory
backup. A multi-record operation is not an atomic filesystem transaction;
keep a backup and inspect the vault after unexpected interruption.

## Upgrade and operational checks

Run uv sync --locked, stop old processes and restart with consistent variables.
Run Ruff and pytest from the checkout, and verify the CI run for the exact
commit. A successful build and unit suite does not certify every client,
external model, filesystem or approximate retrieval configuration.
Use a disposable project for smoke tests and inspect client permissions.
See SECURITY.md and INTEGRATIONS.md for details. The experimental benchmarks
are not claims of real-agent accuracy or savings.

## Rollback

Stop clients, restore the reviewed previous code and its locked environment,
restore an offline backup if a format change requires it, and rebuild SQLite.
Do not blindly restore an old snapshot over newer authoritative Markdown.
