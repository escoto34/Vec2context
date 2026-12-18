"""Run from a local checkout with both CLI clients and a synced .venv on Linux."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile


def check_codex(live=False):
    from vec2context.telemetry import publish, codex_sample

    with subprocess.Popen(
        ["codex", "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:

        def rpc(method, params, request_id=None):
            msg = {"method": method, "params": params}
            if request_id is not None:
                msg["id"] = request_id
            print(json.dumps(msg), file=process.stdin, flush=True)
            if request_id is None:
                return
            for line in process.stdout:
                reply = json.loads(line)
                if reply.get("id") == request_id:
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply["result"]
            raise RuntimeError("app-server exited")

        try:
            rpc(
                "initialize",
                {
                    "clientInfo": {"name": "vec2context_check", "version": "0.1.0"},
                    "capabilities": {"experimentalApi": True},
                },
                1,
            )
            rpc("initialized", {})
            hooks = rpc("hooks/list", {}, 2)
            assert "vec2context-hook" in str(hooks), hooks
            print("Codex recognized hooks")
            inventory = rpc("mcpServerStatus/list", {"serverName": "vec2context"}, 3)
            names = set(inventory["data"][0]["tools"])
            assert "context_retrieve" in names
            assert ("memory_store" in names) != live
            print("Codex discovered", len(names), "tools")
            thread = rpc("thread/start", {"ephemeral": True, "cwd": os.getcwd(),
                                          "approvalPolicy": "never", "sandbox": "read-only"}, 4)
            thread_id = thread["thread"]["id"]
            if live:
                rpc("turn/start", {"threadId": thread_id, "input": [
                    {"type": "text", "text": "Return only OK. Do not call tools."}]}, 5)
                sample = None
                for line in process.stdout:
                    event = json.loads(line)
                    if event.get("params", {}).get("threadId") != thread_id:
                        continue
                    if event.get("method") == "thread/tokenUsage/updated":
                        sample = codex_sample(event, thread_id)
                        publish(Path.cwd() / "usage.json", "synthetic", sample)
                    if event.get("method") == "turn/completed":
                        break
                if sample is None:
                    raise RuntimeError("No usable tokenUsage event from local provider")
                result = rpc("mcpServer/tool/call", {"threadId": thread_id, "server": "vec2context",
                             "tool": "context_budget_status", "arguments": {}}, 6)
                state = result["structuredContent"]["budget_state"]
                assert state["reported_used"] == sample.used
                print("Live Codex usage", sample.used, sample.capacity, state["action"])
                return
            # Bind this single ephemeral client to a launcher-selected channel.
            for i, used in enumerate((1, 8192, 15800, 16384)):
                event = {"method": "thread/tokenUsage/updated", "params": {
                    "threadId": thread_id, "tokenUsage": {"modelContextWindow": 16384,
                        "last": {"inputTokens": used, "outputTokens": 0, "totalTokens": used}}}}
                publish(Path.cwd() / "usage.json", "synthetic", codex_sample(event, thread_id))
                result = rpc("mcpServer/tool/call", {"threadId": thread_id, "server": "vec2context",
                             "tool": "context_retrieve", "arguments": {}}, 5+i)
                assert result["structuredContent"]["ok"] == (used < 15800), result
            print("Codex thread passed four synthetic budget checks")
        finally:
            process.terminate()


def check_claude(examples):
    config = json.loads(examples["claude.mcp.json"])["mcpServers"]["vec2context"]
    subprocess.run(
        ["claude", "mcp", "add-json", "vec2context", json.dumps(config)],
        check=True,
        timeout=10,
    )
    state = subprocess.check_output(
        ["claude", "mcp", "get", "vec2context"], text=True, timeout=20
    )
    print(state)
    assert "Connected" in state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", help="Run a live Codex turn with a locally installed model")
    parser.add_argument("--window", type=int, help="Actual context size configured in the local engine")
    args = parser.parse_args()
    if args.ollama:
        if "cloud" in args.ollama.casefold() or not args.window or args.window < 1:
            parser.error("Specify a local Ollama model and its actual --window")
    base = Path(__file__).resolve().parent
    examples = {
        p.name: p.read_text().replace("/absolute/path", str(base.parent))
        for p in base.iterdir()
        if p.suffix in {".json", ".toml"}
    }
    with tempfile.TemporaryDirectory() as root:
        os.chdir(root)
        path = os.environ["PATH"]
        os.environ.clear()
        os.environ.update(
            HOME=root,
            PATH=path,
            CODEX_HOME=root,
            CLAUDE_CONFIG_DIR=root,
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            # The disposable client check needs no remote plugin repositories.
            GIT_ALLOW_PROTOCOL="file",
        )
        if args.ollama:
            inventory = subprocess.check_output(["ollama", "list"], text=True,
                                                env={"PATH": path, "HOME": root,
                                                     "OLLAMA_HOST": "127.0.0.1:11434"})
            if args.ollama not in {line.split()[0] for line in inventory.splitlines()[1:] if line.strip()}:
                parser.error("Only a locally installed Ollama tag is accepted")
        config = examples["codex.config.toml"].replace(
            "env = {", f'env = {{ VEC_HOME = "{root}/vault", VEC_TELEMETRY_FILE = "{root}/usage.json", '
            'VEC_TELEMETRY_SESSION = "synthetic", ')
        if args.ollama:
            config = config.replace("env = {", 'env = { VEC_MCP_READ_ONLY = "1", VEC_MCP_PROFILE = "standard", ')
            config = f"""model_provider = "local-ollama"
model = {json.dumps(args.ollama)}
model_context_window = {args.window}
[features]
shell_tool = false
[model_providers.local-ollama]
name = "local-ollama"
base_url = "http://127.0.0.1:11434/v1"
wire_api = "responses"
requires_openai_auth = false
""" + config
        Path("config.toml").write_text(config)
        Path("hooks.json").write_text(examples["codex.hooks.json"])
        Path("settings.json").write_text(examples["claude.hooks.json"])
        signal.alarm(150 if args.ollama else 50)
        check_claude(examples)
        check_codex(bool(args.ollama))


if __name__ == "__main__":
    main()
