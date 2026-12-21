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
backup.

### Recovery in 0.3

Use a private local Linux filesystem with reliable locks, atomic rename and
directory fsync. Upgrade every client together. Merges, imports, skill approval
and withdrawal write a private redo journal under the scope lock. Allow free
space for all pending records, the largest replacement and SQLite. A client
can receive an error even after commit. Stop other clients and reopen with
`memory_stats` before deciding whether to retry. Recheck the affected IDs and
versions. Rebuild the index if necessary.

A failed preparation leaves no committed changes. The next opening removes
`.vec-prepare-v1`. After the rename to `.vec-redo-v1`, opening completes
verified replacements before exposing any records. A checksum failure, invalid
scope, unexpected file or external edit blocks replay. Preserve the **entire**
directory, including hidden files, and compare the affected files to a reviewed
offline backup in an isolated location before repair. Never delete a pending
journal to force a restart. Do not downgrade while a journal is pending.
Replay checks destinations during validation and again when applying each
record. A conflicting edit leaves the committed journal pending. If some
records were already written, they remain in place. Preserve the conflicting
draft separately and compare against a trusted backup. Only resume after
the affected target matches its expected previous or final state, which can
include absence for a new or withdrawn file. Reopen under the same scope
and check IDs, versions and any published skill. Do not retry the original
request just because the first client reported an error.

The scope lock covers cooperating clients. Stop external editors and sync
agents during recovery. There is still a race between a final check and a
rename or unlink by a process that ignores the lock. A journal checksum
detects corruption and does not authenticate its author. Treat private vault
access as trusted. Never load an untrusted journal into a live vault.
Direct filesystem readers can see intermediate states. Sidecar evidence,
single-use grants and the audit log are outside the batch transaction.
A crash can leave missing audit entries or unreferenced private temporary files.

### Optional file events

Use `uv sync --locked --extra dense --extra events` and launch the persistent
server with `VEC_FS_EVENTS=1`. This opts into a Linux inotify queue drained by
the next operation. No daemon, prompts or transcript watcher are involved.
Missing dependency, incomplete cache, watch loss, overflow, fork, timeout
(60 seconds), changed scope or rebuild force directory reconciliation.
External SQLite changes and index-free openings invalidate the shortcut for
manifest checks. A silent event loss can delay detection until reconciliation.
Inotify cannot reliably observe changes through mmap, other hard links or
network filesystems. Keep the default scan when immediate external detection
matters. Stop clients before manual edits. Force a full validation with
`memory_reindex`. To disable, unset both cache options and restart.

The default snapshot holds at most 4096 records and 16 MiB of Markdown.
`VEC_LARGE_CACHE=1` increases those bounds to 250000 and 256 MiB even without events.
With `VEC_FS_EVENTS=0`, each opening still checks file signatures. Previously
the higher ceiling only applied when events were enabled. Unset the flag
to retain the smaller ceiling. `VEC_RECORD_CACHE=0` disables both sizes.
Actual process memory can be many times larger. Each opening still allocates
a mapping, and exact cosine still examines the whole embedding index.
Use `VEC_TRACK_USAGE=0` to suppress access counter writes on reads. This also
changes the frequency signal used for skill discovery. Unset to resume tracking.

### Optional usage metadata (Lab)

Set `VEC_TRACK_USAGE=sidecar` in the launcher to update a private
`<record-id>.usage` file instead of rewriting the complete note on each
tracked read. The same scope lock serializes updates. The counter stores
a file fingerprint (device, inode, size, mtime and ctime), absolute count and
UTC access time. These reveal usage patterns. Protect them like the vault.
They never supply content or authorize actions. Markdown remains authoritative.

Use consistent, updated clients. All modes load matching counters. Mode
`0` and read-only hosts suppress updates. Unset the option or use `1` to
fold the current count into Markdown on the next tracked read. An edit via
the API also incorporates the count. A stale counter may remain until
deletion or a later sidecar write. It is ignored after the file fingerprint
changes. Removing a note through the API also removes its counter.

A raw filesystem copy, external edit or move to a new device may invalidate
counters. Use the normal reviewed export for portable snapshots with current
counts. Older clients ignore the auxiliary files. Do not downgrade before
exporting if counts matter. Malformed metadata can block opening a vault.
Stop all clients, back up the private directory, and isolate the affected
`.usage` file outside the vault. Reopen to use the last Markdown counters.
This discards any usage increments recorded only in that file.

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
