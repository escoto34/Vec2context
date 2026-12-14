---
name: vec-curate
description: Curate durable facts, decisions and checkpoints in Vec2context when asked to remember, reconcile or forget project knowledge.
---

If memory_search is available, use it before writing; otherwise use context_retrieve. Prefer explicit user statements, hard-won fixes and tested decisions. Skip secrets, transcripts and disposable details. Supply one atomic title and content, a source with stable section or commit, and brief evidence. Set validation honestly. Use context_checkpoint for explicit working state. In standard or advanced mode use level 2 for durable facts and level 3 for episodes. In compact mode memory_store handles durable facts; use inference unless the fact was explicitly supplied by the user.

For conflicts inspect memory_evidence on each ID when available, otherwise read memory_get and verify the cited source. Explain discrepancies and propose a merged record preserving both sources. If available, memory_update replaces all draft fields and requires the current version; otherwise ask the user to review or use an advanced session. Prefer superseded with a relation for changed facts. For erasure identify exact IDs and warn about independent backups. Ask the user to authorize sensitive operations locally. Never grant yourself access.
