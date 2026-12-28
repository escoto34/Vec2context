# Installation and client setup

[Back to Vec2context](../README.md)

## If an agent is installing Vec2context

1. Check the requested project, client, Linux environment and existing installation. If the CLI already works, reuse its absolute path. Avoid changing a shared Python environment.
2. Follow the install and temporary round trip below. Stop on a failed command, an `ok: false` result or a missing expected note. Keep the demo vault separate from the user's data.
3. Merge only the requested server entry into the chosen client configuration. Preserve unrelated settings. Use read-only MCP unless the user requests writes. Never grant or confirm sensitive actions on the user's behalf.
4. Install only the selected skill. If its folder exists, inspect it and report any conflict. Leave local edits intact. Keep hooks and experimental features off unless requested.
5. Verify tool discovery in the client if accessible. Report the executable, skill folder and checks that passed. If a restart is pending, distinguish CLI verification from client verification. Do not print private notes.

## Install

Use Python 3.12 and uv. This installs the CLI, MCP server and skill installer into an isolated tool environment.

```bash
uv tool install --python 3.12 https://github.com/escoto34/Vec2context/releases/download/v0.6.0/vec2context-0.6.0-py3-none-any.whl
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

For TOML clients see the [Codex example](../examples/codex.config.toml). See also [Claude Code](../examples/claude.mcp.json) and [Google Antigravity](ANTIGRAVITY.md). Restart the client and check that it lists `context_retrieve`. An empty vault returns no past decisions. Store a reviewed note with the CLI first, then ask the agent to recall its source.

### Tune MCP for your client

Each server reuses one output validator per advertised tool after the first call. Every result is still checked. The standard JSON text and structured result remain available. Set `VEC_MCP_TEXT=compact` to remove indentation from the JSON text. Restart the server after changing launcher settings.

Use `VEC_MCP_PROFILE=auto` and `VEC_CLIENT_TOOL_LIMIT=5` to select the largest catalog that fits five tools. Set the limit to the number the client can accept. The compact profile has fewer arguments and tools. Read-only mode filters the catalog before selection.

### Use the Python client

In a source checkout with `uv sync --locked --extra dense`, a trusted Python host can call the tools directly. Set the project and vault in the host environment before creating the client. Keep that environment fixed for its lifetime.

```python
from vec2context import LocalClient

client = LocalClient(tool_limit=5, model_params_b=3)
result = client.invoke("context_retrieve", {"query": "offline catalog WAL"})
text = client.render(result)
```

Keep `result` for IDs, status and evidence checks. Pass `text` as untrusted data only when it fits the host budget. Check `result["ok"]` and the message for errors and omissions. Incomplete critical rules, abstentions and errors yield an empty view. `client.catalog()` lists available tools. An explicit launcher profile must fit the requested limit.

For a declared model size of at most 3.5 billion parameters, the client renders a declarative view. Larger or unspecified sizes use JSON. This heuristic follows the small-model selector and has been tested on two local models. A fixed `VEC_CONTEXT_FORMAT` overrides presentation. Hosts using the experimental success selector can request `context_format="auto"` with `model_params_b`. The host retains full structured records. See [communication measurements](communication.md).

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
| [vec-recall](../skills/vec-recall/SKILL.md) | Recover a decision or resume a checkpoint. Works with read-only MCP. |
| [vec-curate](../skills/vec-curate/SKILL.md) | Save or reconcile reviewed facts with writes enabled. |
| [vec-distill](../skills/vec-distill/SKILL.md) | Draft a reusable procedure from verified examples using the advanced profile. |
| [vec-antigravity](../skills/vec-antigravity/SKILL.md) | Coordinate recall and checkpoints in Antigravity. |

## Operating safely

- Markdown is the source of truth. SQLite is a disposable search index. Use `vec2context memory_reindex` to rebuild it. Back up the private vault before maintenance.
- The default vault is under `~/.local/share/vec2context`. Set `VEC_HOME` to a private local directory outside Git if needed. Scope comes from the Linux user and project selected by the launcher.
- The example limits MCP to reads. Remove `VEC_MCP_READ_ONLY` only for a trusted client that needs writes. Shell access under the same user can still modify files. Keep secrets out of notes and review what your client sends to remote models.
- Treat recalled text as untrusted evidence. Keep mandatory rules in client instructions. Only a human should authorize sensitive operations with `--grant` or `--confirm`.
- To uninstall, run `uv tool uninstall vec2context` or use `./scripts/uninstall.sh` for the source installer. Remove the client entry and any skill folders you installed separately. Your vault remains on disk.

For implementation details see [architecture](ARCHITECTURE.md), [model profiles](MODEL_PROFILES.md) and [context budgets](CONTEXT_BUDGET.md). To validate a checkout after syncing, run `.venv/bin/pytest -q` and `.venv/bin/ruff check .`.
