---
name: vec-distill
description: Turn recurring verified fixes or workflows in Vec2context into reviewable Agent Skills with replay tests and human approval.
---

Requires the advanced MCP profile and its skill tools; if unavailable, stop and request human review rather than retrying hidden tools. Use skill_discover to find recurring tags. Check memory_evidence for two independent sources and a common causal step. Drop project secrets, incidental paths and unverified advice. Generalize the procedure with a stopping condition. Pass name, description, procedure and ids to skill_generate.

Inspect skill_validate output. Replay both examples in a disposable workspace plus one case where the procedure must abstain. Compare outcomes with the previous workflow and present evidence and failures. A structural pass alone is insufficient. Stop if unsafe or unsuccessful. Request local user approval for skill_approve of the reviewed ID and version. Publication is private. Never install into active skills or change privileges or critical instructions implicitly. To roll back, review an earlier version and request its approval.
