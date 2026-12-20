import json
import os
import subprocess
import sys

import pytest

from vec2context import TOOLS, telemetry
from vec2context.doctor import diagnose
from vec2context.profiles import ToolSurface


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.startswith("VEC_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "private_vault"))
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "strict")
    yield
    assert not (tmp_path / "private_vault").exists()


def test_effective_profile(monkeypatch):
    monkeypatch.setenv("VEC_MCP_PROFILE", "auto")
    monkeypatch.setenv("VEC_MCP_READ_ONLY", "1")
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "warn")
    config = diagnose()["config"]
    surface = ToolSurface()
    assert config["profile"] == surface.profile
    assert config["tools"] == len(surface.tools)
    assert config["catalog_bytes"] == len(json.dumps(surface.catalog(), ensure_ascii=False).encode())
    assert config["VEC_EVIDENCE_POLICY"] == "warn"
    assert "doctor" not in TOOLS


@pytest.mark.parametrize("used,reason", [(0, "resume"), (4000, "resume"), (8192, "budget_blocked")])
def test_sample(tmp_path, monkeypatch, used, reason):
    path = tmp_path / "local_only"
    monkeypatch.setenv("VEC_TELEMETRY_FILE", str(path))
    monkeypatch.setenv("VEC_TELEMETRY_SESSION", "secret_session")
    assert diagnose()["telemetry"] == "unavailable"
    telemetry.publish(path, "secret_session", telemetry.Sample(8192, used))
    before = path.read_bytes()
    report = diagnose("continua")
    assert report["preventive"] == reason
    assert path.read_bytes() == before
    assert "secret_session" not in json.dumps(report)
    assert str(tmp_path) not in json.dumps(report)


def test_invalid_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_MCP_PROFILE", "sensitive_value")
    monkeypatch.setenv("VEC_E5_DIR", str(tmp_path))
    monkeypatch.setenv("VEC_TELEMETRY_SESSION", "sensitive_value")
    monkeypatch.setenv("VEC_RELATION_DEPTH", "sensitive_value")
    report = diagnose("sensitive_value")
    assert not report["ok"]
    assert {"model.onnx", "tokenizer.json", "telemetry_settings", "VEC_RELATION_DEPTH",
            "VEC_MCP_PROFILE_OR_TOOL_LIMIT"} <= set(report["errors"])
    assert "sensitive_value" not in json.dumps(report)
    assert str(tmp_path) not in json.dumps(report)


@pytest.mark.parametrize("args,code", [(["-"], 0), (["--grant"], 2), (["--private_input"], 2)])
def test_cli(args, code):
    proc = subprocess.run([sys.executable, "-c", "from vec2context import main; main()", "doctor", *args],
                          input="auth login private_input", capture_output=True, text=True)
    assert proc.returncode == code
    assert "private_input" not in proc.stdout + proc.stderr
    if not code:
        assert json.loads(proc.stdout)["preventive"] == "task"


def test_no_intent_and_disabled(monkeypatch):
    assert diagnose("hola")["preventive"] == "no_plan"
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "off")
    assert diagnose("continua")["preventive"] == "disabled"
