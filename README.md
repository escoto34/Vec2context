# Vec2context

**Local project memory for coding agents.** Bring a past decision, its source and the last checkpoint into the next session without pasting the entire project history.

[Download](https://github.com/escoto34/Vec2context/releases/latest) · [Install](#install) · [Client setup](docs/setup.md#connect-an-agent) · [Benchmarks](#when-does-retrieval-help) · [Agent instructions](docs/setup.md#if-an-agent-is-installing-vec2context)

**Best suited to small context windows and long project histories.** On 29 programming queries, the default search sent **95.5% less context** than including every note. It found the expected note on 22 of the 24 answerable queries.

![Estimated tokens per query fell from 1,580 to 71. Retrieval found 22 of 24 targets and returned empty context on four of five unrelated queries.](docs/context.svg)

[See the model tests](#when-does-retrieval-help) · [Search at 10,000 notes](#large-projects) · [MCP latency and model formats](docs/communication.md) · [Browse the measurements](benchmarks/results/)

## Install

On Linux with uv, install the CLI and MCP server, then check the configuration.

```bash
uv tool install --python 3.12 https://github.com/escoto34/Vec2context/releases/download/v0.6.0/vec2context-0.6.0-py3-none-any.whl
vec2context doctor
```

[Connect the server](docs/setup.md#connect-an-agent) using `vec2context serve` and a unique `VEC_PROJECT`. Start with read-only MCP. To teach your agent when to recall decisions, choose the command for your project.

| Client | Install the recall skill |
| --- | --- |
| Codex | `vec2context-skills vec-recall .agents/skills` |
| Claude Code | `vec2context-skills vec-recall .claude/skills` |
| Google Antigravity | [Plugin setup](docs/ANTIGRAVITY.md) |

[Python client](docs/setup.md#use-the-python-client) · [Try a disposable example](docs/setup.md#try-a-round-trip) · [Browse all four skills](docs/setup.md#install-a-skill) · [Download skills ZIP](https://github.com/escoto34/Vec2context/releases/download/v0.6.0/vec2context-skills-0.6.0.zip)

## What the model gets

Ask *“Why does the offline catalog use WAL?”* If your team saved the decision, the agent can retrieve a short note, open the evidence behind it and check the cited source before proposing an edit. After a handoff, it can resume from a saved checkpoint.

The model sees the text your client supplies. Its weights and window size stay the same. Markdown holds the notes. SQLite provides a rebuildable local search index. Default search runs on CPU without network calls or a model download.

## When does retrieval help?

Small models often have little room for both project history and working code. The following experiment gives each model the same ten Python tasks, once with all the project notes and once with selected evidence. The order alternates by task. Hidden checks grade the generated code.

![Mean input tokens, median request time and tasks solved on a 94-note history for MiniCPM5, Qwen2.5 and Gemma 4.](docs/models.svg)

<!-- model-summary -->
With 94 notes, the three models used **93.4–94.0% fewer input tokens**. Tasks solved out of ten (full history → selected context) were MiniCPM5 2B 4 → 4, Qwen2.5 3B 3 → 5, Gemma 4 E4B 5 → 7.
<!-- /model-summary -->

![Full history and retrieval compared on six layouts, including short histories, conflicts and overflow.](docs/tasks.svg)

These runs use **experimental progressive retrieval** and model-specific formatting. With 11 notes and the key fact near the start, Gemma solved 9 tasks with full history and 7 with selected evidence. Keep a short, relevant handoff intact when it already fits. [Model settings, costs and failures](docs/BENCHMARKS.md#coding-with-local-models)

### Default search

On a separate [59-session sample](docs/BENCHMARKS.md#longer-histories), default search selected **723 estimated tokens per question** from **287,439** available, with **96.7% mean recall at ten results**. This measures how much relevant evidence reached the context. Check the original source for critical decisions.

![Exact answers out of 29 with full history, default retrieval and no notes.](docs/reader.svg)

On [29 short questions](docs/BENCHMARKS.md#reader-repair-and-replay), default search helped all three models answer more questions than they could with no notes. Full history gave MiniCPM and Qwen more exact answers. Gemma tied.

### Large projects

![Median and p95 search latency for 1,000, 5,000 and 10,000 synthetic notes with default settings and the optional Linux watcher and larger cache.](docs/scale.svg)

<!-- scale-summary -->
At 10,000 synthetic notes, median lookup took **605 ms** with default settings and **19 ms** with Linux filesystem events and the larger record cache.
<!-- /scale-summary -->

The larger cache requires more memory. With events alone, the watcher was inactive at 5,000 and 10,000 notes. [Scale setup and trade-offs](docs/BENCHMARKS.md#api-and-scale)

[Methods, costs and raw data](docs/BENCHMARKS.md) · [Documentation](docs/README.md) · [Production guide](docs/PRODUCTION.md) · [Security](docs/SECURITY.md) · [MIT license](LICENSE)

Keep the vault outside Git. Treat retrieved text as untrusted evidence. A remote model can receive any notes your client forwards.
