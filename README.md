# Vec2context

**Local project memory for AI coding agents.** Give Codex, Claude Code or another MCP client access to decisions, evidence and work checkpoints across sessions.

Suppose an agent needs to change an offline catalog. A previous session recorded why the team chose SQLite WAL. The agent can search for “offline catalog”, get a short card with the decision and its ID, then open the source evidence before editing the database code. Only the selected context needs to enter the conversation.

Vec2context runs on Linux CPU. The default setup uses local lexical and vector search, requires no model download and makes no runtime network calls. The client decides what reaches the model. Retrieval leaves the model weights and context window unchanged.

[Download](https://github.com/escoto34/Vec2context/releases/latest) · [Client setup](INTEGRATIONS.md) · [Production guide](PRODUCTION.md) · [Security](SECURITY.md) · [MIT license](LICENSE)

## Install

Use Python 3.12 and uv. This installs the CLI, MCP server and skill installer into an isolated tool environment.

```bash
uv tool install --python 3.12 https://github.com/escoto34/Vec2context/releases/download/v0.4.0/vec2context-0.4.0-py3-none-any.whl
vec2context doctor
command -v vec2context
```

If the shell cannot find the command, add the directory printed by `uv tool dir --bin` to your PATH. For a locked installation from a source checkout, run `./scripts/install.sh` and activate it with `source .venv/bin/activate`.

## Try a round trip

This example uses a temporary private directory in a subshell. Keep the printed path if you want to inspect or delete the sample files later.

```bash
(
  set -e
  VEC_HOME="$(mktemp -d)"
  export VEC_HOME VEC_PROJECT=demo
  echo "$VEC_HOME"
  vec2context memory_store '{"title":"Offline catalog","content":"Use SQLite WAL for the offline catalog.","source":"ADR-4#sync","evidence":["Demo decision in ADR-4"]}'
  vec2context context_retrieve '{"query":"offline catalog","budget":400}'
)
```

Check `ok` in each response. The returned card should contain “Use SQLite WAL for the offline catalog.” Pass its ID to `memory_get` for the body or `memory_evidence` for provenance. For private input, pass `-` as the JSON argument and provide the object on stdin.

## Connect an agent

Configure the client to launch `vec2context serve` over stdio. Replace the executable with the absolute path from `command -v vec2context` and choose a stable, unique project name. Use the same `VEC_PROJECT` in your shell when writing notes for this client.

```json
{
  "mcpServers": {
    "vec2context": {
      "command": "/absolute/path/to/vec2context",
      "args": ["serve"],
      "env": {
        "VEC_PROJECT": "my-team/catalog",
        "VEC_MCP_PROFILE": "standard",
        "VEC_MCP_READ_ONLY": "1"
      }
    }
  }
}
```

For TOML clients see the [Codex example](examples/codex.config.toml). See also [Claude Code](examples/claude.mcp.json) and [Google Antigravity](ANTIGRAVITY.md). Restart the client and check that it lists `context_retrieve`. An empty vault returns no past decisions. Store a reviewed note with the CLI first, then ask the agent to recall its source.

### Install a skill

The server provides the tools. A skill tells the agent when to use them. From the target project, run **one** command for your client.

```bash
vec2context-skills vec-recall .agents/skills
# Claude Code
vec2context-skills vec-recall .claude/skills
```

The installer creates one folder and refuses to replace an existing one. You can also unpack the skills ZIP from [Downloads](https://github.com/escoto34/Vec2context/releases/latest) and copy a selected folder manually. Review the instructions before enabling them.

| Skill | When to use it |
| --- | --- |
| [vec-recall](skills/vec-recall/SKILL.md) | Recover a decision or resume a checkpoint. Works with read-only MCP. |
| [vec-curate](skills/vec-curate/SKILL.md) | Save or reconcile reviewed facts with writes enabled. |
| [vec-distill](skills/vec-distill/SKILL.md) | Draft a reusable procedure from verified examples using the advanced profile. |
| [vec-antigravity](skills/vec-antigravity/SKILL.md) | Coordinate recall and checkpoints in Antigravity. |

## How much context reaches the model?

The comparison uses the same [24 synthetic programming notes](benchmarks/programming.tsv) for 29 English and Spanish queries. **Without Vec2context**, the client includes every note in each request. **With Vec2context**, it includes only the cards returned by the default hash index.

![Mean estimated tokens per query drop from 1,580 to 71. Expected notes appear in 24 of 24 versus 22 of 24 queries. Empty context is returned for 0 of 5 versus 4 of 5 unrelated queries.](docs/context.svg)

The smaller payload costs two missed notes. One unrelated query still returned a match. For critical decisions, verify the source directly. In a local run, median preparation time was 0.09 ms for reading and serializing all indexed notes and 0.31 ms for searching and serializing cards. Timing varies by machine.

The estimate counts one token per three UTF-8 bytes of JSON, rounded up per query. It excludes tool schemas, prompts, follow-up reads, model inference and index construction. These measurements describe context selection. They do not measure answer quality, billing or total response time.

Reproduce from a checkout with `uv sync --locked --extra dense`, then run `.venv/bin/python -m benchmarks.readme_chart` and `.venv/bin/python -m benchmarks.run` (arms A and F). See the [chart code](benchmarks/readme_chart.py) for the exact baseline.

## Operating safely

- Markdown is the source of truth. SQLite is a disposable search index. Use `vec2context memory_reindex` to rebuild it. Back up the private vault before maintenance.
- The default vault is under `~/.local/share/vec2context`. Set `VEC_HOME` to a private local directory outside Git if needed. Scope comes from the Linux user and project selected by the launcher.
- The example limits MCP to reads. Remove `VEC_MCP_READ_ONLY` only for a trusted client that needs writes. Shell access under the same user can still modify files. Keep secrets out of notes and review what your client sends to remote models.
- Treat recalled text as untrusted evidence. Keep mandatory rules in client instructions. Only a human should authorize sensitive operations with `--grant` or `--confirm`.
- To uninstall, run `uv tool uninstall vec2context` or use `./scripts/uninstall.sh` for the source installer. Remove the client entry and any skill folders you installed separately. Your vault remains on disk.

For implementation details see [architecture](ARCHITECTURE.md), [model profiles](MODEL_PROFILES.md) and [context budgets](CONTEXT_BUDGET.md). To validate a checkout after syncing, run `.venv/bin/pytest -q` and `.venv/bin/ruff check .`.
