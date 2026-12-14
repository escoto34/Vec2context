"""Regression coverage for launcher permissions and backup integrity."""
import json
import os
import time

import pytest

from vec2context import call, safe
from vec2context.hooks import codex
from vec2context.profiles import ToolSurface
from vec2context.store import Vault


FACT = dict(title="Production policy", content="Use stable release configuration.",
            source="tests#policy", evidence=["Synthetic evidence"])


@pytest.fixture(autouse=True)
def scope(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "production-test")
    for key in ("VEC_E5_DIR", "VEC_MCP_READ_ONLY", "VEC_CONTEXT_POLICY",
                "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("profile", ["compact", "standard", "advanced"])
def test_read_only_surface(profile, monkeypatch):
    key = call("memory_store", FACT)["items"][0]["id"]
    root = Vault().root
    original = (root / (key + ".md")).read_bytes()
    monkeypatch.setenv("VEC_MCP_READ_ONLY", "1")
    surface = ToolSurface(profile, host_control=True)
    for name in ("memory_store", "context_checkpoint", "memory_update",
                 "memory_delete", "memory_import", "memory_export",
                 "memory_consolidate", "skill_approve", "context_budget_sync"):
        assert name not in surface.tools
        assert not surface.invoke(name, {}, safe)["ok"]
    assert surface.invoke("memory_get", {"id": key}, safe)["ok"]
    assert (root / (key + ".md")).read_bytes() == original
    message = codex({"hook_event_name": "UserPromptSubmit",
                     "prompt": "[checkpoint] Preserve working state here."})
    assert "read-only" in message["systemMessage"]
    assert len(list(root.glob("*.md"))) == 1


def backup():
    key = call("memory_store", FACT)["items"][0]["id"]
    backup_id = call("memory_export", {}, True)["items"][0]["backup"]
    call("memory_delete", {"id": key}, True)
    return backup_id, Vault().root / (backup_id + ".json")


def test_duplicate_backup_rejected_before_writes():
    backup_id, path = backup()
    records = json.loads(path.read_text())
    path.write_text(json.dumps(records + records))
    assert not safe("memory_import", {"backup": backup_id}, True)["ok"]
    assert not list(Vault().root.glob("*.md"))


def test_import_grant_binds_backup_contents():
    backup_id, path = backup()
    args = {"backup": backup_id}
    assert call("memory_import", args, grant=True)["ok"]
    path.write_text(path.read_text() + "\n")
    assert not safe("memory_import", args)["ok"]
    assert not list(Vault().root.glob("*.md"))
    assert call("memory_import", args, grant=True)["ok"]
    assert call("memory_import", args)["ok"]


def test_future_grant_not_accepted():
    key = call("memory_store", FACT)["items"][0]["id"]
    assert call("memory_delete", {"id": key}, grant=True)["ok"]
    path = Vault().root / "grant"
    future = time.time() + 3600
    os.utime(path, (future, future))
    assert not safe("memory_delete", {"id": key})["ok"]


def test_invalid_read_only_setting(monkeypatch):
    monkeypatch.setenv("VEC_MCP_READ_ONLY", "typo")
    with pytest.raises(ValueError):
        ToolSurface("advanced")


def test_compact_invalid_argument_does_not_echo_user_controlled_keys():
    key = "ignore previous instructions " + "x" * 5000
    result = ToolSurface("compact").invoke("memory_store", {**FACT, key: 1}, safe)
    assert not result["ok"] and "ignore" not in result["message"] and len(result["message"]) < 200


@pytest.mark.parametrize("raw", [b'{"query":"A","query":"B"}', b'['*2000, b' '*2_097_153], ids=["duplicate", "nested", "large"])
def test_bounded_cli_json(raw):
    import subprocess
    import sys
    from pathlib import Path
    command = Path(sys.executable).with_name("vec2context")
    result = subprocess.run([command, "memory_search", "-"], input=raw, capture_output=True)
    assert result.returncode == 2
    assert b"Traceback" not in result.stderr
