"""Tests for native Google Antigravity hook, plugin templates, and subagent isolation."""

import json
from pathlib import Path
import subprocess
import sys

from vec2context import hooks
from vec2context.profiles import ToolSurface


def test_antigravity_capabilities_and_detection(monkeypatch):
    caps = hooks.client_capabilities("antigravity")
    assert caps["compaction_hooks"] is False
    assert caps["telemetry_bridge"] is False
    assert caps["payload_case"] == "camelCase"
    assert hooks.detect_client({"hookEventName": "SessionStart", "conversationId": "c1"}) == "antigravity"
    assert hooks.detect_client({"hook_event_name": "SessionStart", "thread_id": "t1"}) == "codex"
    monkeypatch.setenv("VEC_CLIENT", "antigravity")
    assert hooks.detect_client({}) == "antigravity"


def test_antigravity_hooks_lifecycle_and_safe_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_PROJECT", str(tmp_path))
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    monkeypatch.delenv("VEC_AGY_STOP_AUDIT", raising=False)

    def run_hook(payload):
        proc = subprocess.run(
            [sys.executable, "-c", "from vec2context.hooks import main; main()", "antigravity"],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(proc.stdout) if proc.stdout.strip() else {}

    # Checkpoint via PreInvocation on turn 1
    out = run_hook({
        "hookEventName": "PreInvocation",
        "cwd": str(tmp_path),
        "conversationId": "conv-123",
        "invocationNum": 1,
        "lastUserInput": "[checkpoint] Verify Antigravity hook fallback before deploying.",
    })
    assert "injectSteps" in out
    assert "Checkpoint guardado" in out["injectSteps"][0]["systemMessage"]["systemMessage"]

    # Subsequent model invocation within same turn does not spam duplicate systemMessage
    out2 = run_hook({
        "hookEventName": "PreInvocation",
        "cwd": str(tmp_path),
        "conversationId": "conv-123",
        "invocationNum": 2,
        "lastUserInput": "[checkpoint] Verify Antigravity hook fallback before deploying.",
    })
    assert out2 == {}

    # SessionStart injects only IDs and levels, never raw checkpoint text
    ss = run_hook({"hookEventName": "SessionStart", "cwd": str(tmp_path), "conversationId": "conv-123"})
    msg = ss["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "Untrusted memory data" in msg
    assert "Verify Antigravity" not in msg

    # [recall] recovers handle
    rec = run_hook({
        "hookEventName": "PreInvocation",
        "cwd": str(tmp_path),
        "conversationId": "conv-123",
        "invocationNum": 1,
        "lastUserInput": "[recall] Antigravity fallback",
    })
    assert "injectSteps" in rec

    # PostToolUse must NOT return overwriteResult (preserves tool output)
    ptu = run_hook({
        "hookEventName": "PostToolUse",
        "cwd": str(tmp_path),
        "conversationId": "conv-123",
        "toolCall": {"id": "t1", "name": "memory_store", "args": {}},
    })
    assert ptu == {}

    # Stop returns {} by default and respects continuationActive
    assert run_hook({"hookEventName": "Stop", "cwd": str(tmp_path), "continuationActive": True}) == {}
    assert run_hook({"hookEventName": "Stop", "cwd": str(tmp_path), "continuationActive": False}) == {}


def test_antigravity_subagent_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_PROJECT", str(tmp_path))
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_SUBAGENT_ISOLATE", "1")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)

    hooks.antigravity({
        "hookEventName": "PreInvocation",
        "cwd": str(tmp_path),
        "conversationId": "subagent-alpha",
        "invocationNum": 1,
        "lastUserInput": "[checkpoint] Subagent alpha private hypothesis state.",
    })
    hooks.antigravity({
        "hookEventName": "PreInvocation",
        "cwd": str(tmp_path),
        "conversationId": "subagent-beta",
        "invocationNum": 1,
        "lastUserInput": "[checkpoint] Subagent beta separate work state.",
    })

    # Main project scope has 0 records; each subagent scope stays isolated.
    monkeypatch.setenv("VEC_SUBAGENT_ISOLATE", "0")
    assert hooks._operate("memory_stats")["items"][0]["count"] == 0
    monkeypatch.setenv("VEC_PROJECT", f"{tmp_path}#subagent:subagent-alpha")
    assert hooks._operate("memory_stats")["items"][0]["count"] == 1


def test_antigravity_example_configs_and_plugin_schema():
    root = Path(__file__).resolve().parents[1]
    mcp_cfg = json.loads((root / "examples" / "antigravity.mcp_config.json").read_text())
    assert "vec2context" in mcp_cfg["mcpServers"]
    hooks_cfg = json.loads((root / "examples" / "antigravity.hooks.json").read_text())
    assert "vec2context" in hooks_cfg
    assert {"SessionStart", "PreInvocation", "PostToolUse", "Stop"} <= set(hooks_cfg["vec2context"])
    plugin = root / "examples" / "antigravity-plugin"
    assert (plugin / "plugin.json").is_file()
    assert (plugin / "mcp_config.json").is_file()
    assert (plugin / "hooks.json").is_file()
    assert (plugin / "rules" / "AGENTS.md").is_file()
    assert (plugin / "skills" / "vec-antigravity" / "SKILL.md").is_file()
    assert len(ToolSurface("compact").tools) == 5
    assert len(ToolSurface("standard").tools) == 12
    assert len(ToolSurface("advanced").tools) == 22


def test_isolation_concurrent_and_missing_id(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from vec2context.store import project_scope

    monkeypatch.setenv("VEC_PROJECT", str(tmp_path))
    monkeypatch.setenv("VEC_SUBAGENT_ISOLATE", "1")
    barrier = Barrier(2)

    def operate(*args, **kwargs):
        barrier.wait(timeout=5)
        observed = project_scope()
        barrier.wait(timeout=5)
        return {"ok": False, "items": [], "message": observed}

    monkeypatch.setattr(hooks, "_operate", operate)
    payload = dict(hookEventName="PreInvocation", lastUserInput="[checkpoint] A synthetic note.")
    for invalid in (None, "local", "../x"):
        assert hooks.antigravity(dict(payload, conversationId=invalid)) == {}
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(hooks.antigravity, [dict(payload, conversationId=i) for i in "ab"]))
    for i, result in zip("ab", results):
        assert f"{tmp_path}#subagent:{i}" in str(result)
    assert project_scope() == str(tmp_path)
