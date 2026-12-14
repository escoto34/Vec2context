# Context policy lab (phase 9)

The purpose of this experimental layer is to test which policies improve task completion, not merely retrieval speed. All switches are controlled by the trusted launcher. The default `off` preserves the previous behavior. No provider SDK or additional production dependency is required.

| VEC_CONTEXT_POLICY | Preventive recall | Evidence | Model writes | Related notes |
|---|---|---|---|---|
| off | off | off | declared | 0 hops |
| adaptive | conservative | warn | inference | 0 |
| strict | conservative | strict | inference | 0 |
| lab | conservative | warn | inference | 2 |

Set `VEC_MCP_PROFILE=compact`, `standard` or `advanced` independently. Override a single feature using `VEC_PREVENTIVE_RECALL=off|conservative|all`, `VEC_EVIDENCE_POLICY=off|warn|strict`, `VEC_MCP_MODEL_WRITES=declared|inference`, `VEC_RELATION_DEPTH=0|1|2|3`. Invalid values are rejected. Configure environment in the MCP launcher and restart the process; configuring the shell alone may not change an already-running server.

## Preventive retrieval

The deterministic bilingual intent router expands common programming intents and skips greetings and explicit hook commands. Opt-in normal UserPromptSubmit hooks expose only opaque handles, not stored content or instructions. The host-side `ContextSession` in `host_context.py` provides a reusable transport contract for measured budget, preflight retrieval and explicit checkpoint/compaction lifecycle. The host must implement trusted `invoke`, `sample`, `request_compaction`, target the same managed process and ensure fresh telemetry. It must present results as untrusted data. The library cannot free a provider's internal context or force its compaction. No transcript capture or background persistence of prompts is added.

## Evidence and temporal state

Set `VEC_PROJECT` to a stable project scope and `VEC_EVIDENCE_ROOT` to the trusted project checkout if needed. From a trusted local terminal, after reviewing the record and the source, run:

```sh
python -m vec2context.evidence_policy bind "$MEMORY_ID" config.json --ttl 604800
printf '%s' '"opaque"' | python -m vec2context.evidence_policy bind-value "$MEMORY_ID" config.json /policy/auth --format json
python -m vec2context.evidence_policy status "$MEMORY_ID"
python -m vec2context.evidence_policy unbind "$MEMORY_ID"
```

The second command is an illustrative scalar example, not a recommendation for an actual authentication setting. JSON Pointer selects a field; TOML is also supported. Only matching typed scalars are anchored. Anchors record hashes, version, scope and expiration rather than a second copy of source content. Path traversal, links, special files, secret-looking paths/values, oversized sources and invalid selectors are rejected. A matching hash does not prove natural-language truth. A changed/expired source is a review signal, not proof a claim is false. `warn` attaches review metadata, `strict` withholds stale/disputed content (including through a stale graph intermediary). It may withhold useful information until reviewed. Review and rebind manually; no automatic destructive updates. Historical `memory_evidence` accepts `at` (timezone-aware ISO8601) or `version`, not both, and reflects recorded revision history, not verified past reality.

With model-write guard enabled, model-facing writes cannot self-assert `user`/`verified`; trusted local review and existing confirmation controls remain available. A failed conflicting write triggers review, not suppression of an existing valid fact.

## Graph retrieval

Explicit memory relations are traversed breadth-first, maximum depth three, maximum 64 examined edges. The search respects status, confidence, level and budget, preserves the primary ranking, deduplicates cycles and fills unused graph slots with ranked results. Relations are not evidence of truth. Graph retrieval remains optional because incorrect relationships may introduce noise.

## Reproduction and ablation

```sh
uv sync --locked --extra dense
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
PYTHONPATH=. .venv/bin/python benchmarks/policy_lab.py
```

`policy_lab.py` is a small synthetic development test, not a held-out corpus or a real LLM session. `agent_matrix.py` prepares and scores paired trials; it does not run LLMs itself. Input cases are JSONL, with unique `id`, `prompt`, `fixture` (isolated repository fixture identifier), ordered prior tasks `history`, and independent grading check identifiers `checks`. Prepare:

```sh
python benchmarks/agent_matrix.py prepare cases.jsonl runs --model small-model-id --model large-model-id --repeats 3
```

The host executes `runner.jsonl` in disposable, identical worktrees with isolated memory, fixed model/settings and no grader access. Native arms must not have access to Vec2context. Use `grader.jsonl` for separate grading and keep `design.jsonl` for scoring. Submit one result per trial ID with `status` (completed/error/timeout), `checks` (mapping of every check ID to boolean), `input_tokens`, `output_tokens`, `tool_errors` (measured nonnegative integers or null), `duration_seconds` (measured), optional `cached_input_tokens`. Never drop timeouts or invent missing token usage. Score:

```sh
python benchmarks/agent_matrix.py score runs/design.jsonl results.jsonl
```

Eight arms: native, base (phase 9 policies off), lab, minus_preventive, minus_evidence, minus_write_guard, minus_graph, strict. Compare paired completion, correctness, latency, token usage, errors and coverage. Before discarding features, predefine acceptable quality/safety loss, use independent tasks and enough repetitions, estimate paired uncertainty, and test interactions. A lower token count alone is not a success criterion. Real client adapters, native engine tests, independent models and external corpus runs still need execution.
