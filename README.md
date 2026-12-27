# Vec2context

**Local project memory for coding agents.** Bring a past decision, its source and the last checkpoint into the next session without pasting the entire project history.

[Download](https://github.com/escoto34/Vec2context/releases/latest) · [Install](#install) · [Client setup](docs/setup.md#connect-an-agent) · [Benchmarks](#when-does-retrieval-help) · [Agent instructions](docs/setup.md#if-an-agent-is-installing-vec2context)

**Especially useful for small models with limited context and projects with long histories.** In a local experiment with 94 notes, three models used roughly **94% fewer input tokens** and solved one or two more Python tasks out of ten.

![Experimental retrieval cut mean input from about 3,100 to about 200 tokens. MiniCPM solved 3 to 5 tasks, Qwen 3 to 4 and Gemma 6 to 7. Median time fell for all three.](docs/models.svg)

These are [recorded experimental runs](docs/measurements.md) with model-specific formatting. With [default search](#default-search), the 24-note fixture averaged **71 estimated tokens per query** instead of 1,580.

## Install

On Linux with uv, install the CLI and MCP server, then check the configuration.

```bash
uv tool install --python 3.12 https://github.com/escoto34/Vec2context/releases/download/v0.4.0/vec2context-0.4.0-py3-none-any.whl
vec2context doctor
```

[Connect the server](docs/setup.md#connect-an-agent) using `vec2context serve` and a unique `VEC_PROJECT`. Start with read-only MCP. To teach your agent when to recall decisions, choose the command for your project.

| Client | Install the recall skill |
| --- | --- |
| Codex | `vec2context-skills vec-recall .agents/skills` |
| Claude Code | `vec2context-skills vec-recall .claude/skills` |
| Google Antigravity | [Plugin setup](docs/ANTIGRAVITY.md) |

[Try a disposable example](docs/setup.md#try-a-round-trip) · [Browse all four skills](docs/setup.md#install-a-skill) · [Download skills ZIP](https://github.com/escoto34/Vec2context/releases/download/v0.4.0/vec2context-skills-0.4.0.zip)

## What the model gets

Ask *“Why does the offline catalog use WAL?”* If your team saved the decision, the agent can retrieve a short note, open the evidence behind it and check the cited source before proposing an edit. After a handoff, it can resume from a saved checkpoint.

The model sees the text your client supplies. Its weights and window size stay the same. Markdown holds the notes. SQLite provides a rebuildable local search index. Default search runs on CPU without network calls or a model download.

## When does retrieval help?

**Use it when project history competes with the work at hand.** A small local model may have little room for both notes and code. A busy project can accumulate hundreds of decisions across sessions. Selecting relevant notes leaves room for the current task in either case.

![Tasks solved with full history and experimental retrieval for 11, 30, 94 and 142 notes and a conflicting-rule case. With 142 notes Qwen went from 0 to 4 and Gemma from 0 to 7 out of ten.](docs/tasks.svg)

With 142 notes, the full history exceeded the window. Ollama rejected all ten MiniCPM requests in that condition. With just 11 notes, Gemma solved **9/10** using full history and **7/10** using retrieval. Keep a short, relevant history intact when it fits.

### Default search

Without Vec2context, the baseline sends all 24 programming notes on each query. With Vec2context, the agent receives selected cards. The test includes 24 answerable queries and five unrelated ones.

![Estimated tokens per query fell from 1,580 to 71. The expected note was present for 22 of 24 queries versus 24 of 24. Four of five unrelated queries received empty context versus zero.](docs/context.svg)

Search cut estimated context by **95.5%** but missed two relevant notes. On a separate [59-session sample](docs/measurements.md#longer-histories), search returned **723** estimated tokens per query from **287,439** available, with **96.7% recall at ten results**. Check the original source for critical decisions.

[Methods, costs and raw data](docs/measurements.md) · [Documentation](docs/README.md) · [Production guide](docs/PRODUCTION.md) · [Security](docs/SECURITY.md) · [MIT license](LICENSE)

Keep the vault outside Git. Treat retrieved text as untrusted evidence. A remote model can receive any notes your client forwards.
