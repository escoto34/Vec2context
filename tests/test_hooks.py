import json
import subprocess
import sys
from pathlib import Path

import pytest

from vec2context import hooks


@pytest.mark.parametrize("adapter", [hooks.codex, hooks.claude])
def test_prompt_modes(adapter, monkeypatch):
    calls = []

    def operate(tool, **params):
        calls.append((tool, params))
        return {
            "ok": True,
            "items": [{"id": "a" * 32, "level": 1, "title": "untrusted title"}],
            "message": "saved",
        }

    monkeypatch.setattr(hooks, "_operate", operate)

    def prompt(text):
        return adapter(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt": text,
                "transcript_path": "private",
            }
        )

    assert prompt("normal prompt") is None
    assert not calls
    data = prompt("[recall] widgets")["hookSpecificOutput"]
    assert data["hookEventName"] == "UserPromptSubmit"
    assert "Untrusted" in data["additionalContext"]
    assert "untrusted title" not in str(data) and "a" * 32 in str(data)
    assert calls.pop() == ("context_retrieve", {"query": "widgets", "budget": 500})
    assert (
        "saved" in prompt("[checkpoint] Use widgets for this release.")["systemMessage"]
    )
    tool, args = calls.pop()
    assert tool == "context_checkpoint"
    assert len(args["operation"]) == 32
    assert args["level"] == 1 and args["content"] == "Use widgets for this release."
    assert "private" not in str(args)
    adapter({"hook_event_name": "SessionStart"})
    assert calls.pop() == ("context_retrieve", {"query": "", "budget": 500})
    adapter(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Bash",
            "tool_response": "private",
        }
    )
    assert not calls
    adapter(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "mcp__vec2context__memory_store",
            "tool_response": "private",
        }
    )
    assert calls.pop() == ("memory_conflicts", {})
    adapter({"hook_event_name": "Stop", "last_assistant_message": "private"})
    assert calls.pop() == ("memory_consolidate", {})


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_hook_stdio(client, monkeypatch):
    monkeypatch.delenv("VEC_PROJECT", raising=False)
    path = Path(__file__).resolve().parents[1] / "examples" / f"{client}.hooks.json"
    config = json.loads(path.read_text())["hooks"]
    assert "PreCompact" in config
    for raw in [
        b'{"hook_event_name":"PreCompact","custom_instructions":"private"}',
        b"private",
        b"x" * 65537,
    ]:
        proc = subprocess.run(
            [sys.executable, "-c", "from vec2context.hooks import main;main()", client],
            input=json.dumps(dict(json.loads(raw), cwd=str(Path.cwd()))).encode()
            if raw.startswith(b"{")
            else raw,
            capture_output=True,
            check=True,
        )
        assert b"private" not in proc.stdout + proc.stderr
        if raw.startswith(b"{"):
            if client == "codex":
                assert "systemMessage" in json.loads(proc.stdout)
            else:
                assert b"checkpoint" in proc.stdout
        else:
            assert not proc.stdout


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_checkpoint_and_restore(tmp_path, client, monkeypatch):
    monkeypatch.setenv("VEC_PROJECT", str(tmp_path))
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.delenv("VEC_E5_DIR", raising=False)

    def submit(event, cwd=tmp_path, **fields):
        return subprocess.check_output(
            [sys.executable, "-c", "from vec2context.hooks import main;main()", client],
            input=json.dumps(dict(hook_event_name=event, cwd=str(cwd), **fields)),
            text=True,
        )

    assert not submit(
        "UserPromptSubmit", tmp_path.parent, prompt="[checkpoint] Should not be saved."
    )
    assert not submit("SessionStart")
    assert "systemMessage" in json.loads(
        submit("UserPromptSubmit", prompt="[checkpoint] Verify rollback on staging.")
    )
    restored = submit("SessionStart")
    assert "memory_get" in restored and "rollback" not in restored
    assert "memory_get" in submit("UserPromptSubmit", prompt="[recall] rollback")
