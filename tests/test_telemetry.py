import json
import os
import subprocess
import sys
import time

import pytest

from vec2context import call
from vec2context.budget import BudgetManager
from vec2context import telemetry as t
from vec2context.store import Vault


@pytest.fixture
def config(tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    file = private / "usage.json"
    monkeypatch.setenv("VEC_TELEMETRY_FILE", str(file))
    monkeypatch.setenv("VEC_TELEMETRY_SESSION", "session-a")
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "telemetry-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    return file, "session-a"


def claude(used=10000):
    return {"session_id": "session-a", "transcript_path": "DO NOT READ",
            "context_window": {"context_window_size": 200000,
                               "used_percentage": 99,
                               "current_usage": {"input_tokens": used,
                                                 "cache_read_input_tokens": 200,
                                                 "cache_creation_input_tokens": 300,
                                                 "output_tokens": 100}}}


def codex(used=10000):
    return {"method": "thread/tokenUsage/updated", "params": {
        "threadId": "session-a", "tokenUsage": {
            "modelContextWindow": 200000,
            "total": {"totalTokens": 99999999},
            "last": {"totalTokens": used + 500, "inputTokens": used,
                     "outputTokens": 500, "cachedInputTokens": 5000,
                     "reasoningOutputTokens": 400}}}}


def test_claude_counts_cache_and_output_not_percentage():
    assert t.claude_sample(claude(), "session-a") == t.Sample(200000, 10600)
    assert t.claude_sample(claude(), "session-b") is None


def test_claude_null_and_zero_not_empty_context():
    event = claude()
    event["context_window"]["current_usage"] = None
    assert t.claude_sample(event, "session-a") is None
    event["context_window"]["current_usage"] = dict.fromkeys(
        ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"), 0)
    assert t.claude_sample(event, "session-a") is None


def test_codex_last_not_lifetime_or_double_count_cache():
    event = codex()
    assert t.codex_sample(event, "session-a") == t.Sample(200000, 10500)
    assert t.codex_sample(event, "session-b") is None
    event["params"]["tokenUsage"]["modelContextWindow"] = None
    assert t.codex_sample(event, "session-a") is None


@pytest.mark.parametrize("count", [True, -1, "5", None, 1.5])
def test_invalid_count(count):
    with pytest.raises(ValueError):
        t.claude_sample(claude(count), "session-a")


def test_over_capacity_stops():
    assert t.codex_sample(codex(200001), "session-a").used == 200000


def test_roundtrip_privacy(config):
    path, session = config
    t.publish(path, session, t.Sample(200000, 5000))
    assert path.stat().st_mode & 0o777 == 0o600
    assert t.read(path, session)[1] == t.Sample(200000, 5000)
    assert t.read(path, "other") is None
    assert set(json.loads(path.read_text())) == {"session", "captured", "available", "capacity", "used"}
    t.publish(path, session, None)
    assert t.read(path, session) is None


@pytest.mark.parametrize("offset", [-t.MAX_AGE_NS - 1000000000, 1000000000])
def test_stale_or_future(config, offset):
    path, session = config
    t.publish(path, session, t.Sample(200000, 5000))
    data = json.loads(path.read_text())
    data["captured"] = time.monotonic_ns() + offset
    path.write_text(json.dumps(data))
    assert t.read(path, session) is None


def test_unsafe_files(config):
    path, session = config
    t.publish(path, session, t.Sample(200000, 5000))
    path.chmod(0o644)
    assert t.read(path, session) is None
    path.unlink()
    os.mkfifo(path, 0o600)
    assert t.read(path, session) is None
    path.unlink()
    path.symlink_to("/dev/null")
    assert t.read(path, session) is None
    path.unlink()
    path.parent.chmod(0o755)
    with pytest.raises(ValueError):
        t.publish(path, session, t.Sample(200000, 5000))


def test_passive_sample_cannot_replenish():
    manager = BudgetManager()
    assert manager.observe(1, t.Sample(200000, 180000))
    manager.charge({"ok": True, "items": []})
    previous = manager.remaining
    assert manager.observe(2, t.Sample(1000000, 1000))
    assert manager.remaining == previous
    assert not manager.observe(1, t.Sample(200000, 1000))
    assert manager.observe(2, t.Sample(200000, 1000))
    assert manager.remaining == previous
    assert manager.observe(3, t.Sample(200000, 199000))
    assert manager.item_budget() == 0


def test_missing_and_full_skip_vault(config, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Retrieval must not open vault")
    monkeypatch.setattr(Vault, "open", fail)
    assert not call("context_retrieve", {})["ok"]
    t.publish(*config, t.Sample(200000, 200000))
    assert not call("memory_search", {"query": "SQLite"})["ok"]
    assert call("context_budget_status", {})["budget_state"]["remaining"] == 0


def test_observation_does_not_reset_after_compaction(config):
    t.publish(*config, t.Sample(200000, 190000))
    assert not call("context_retrieve", {})["ok"]
    t.publish(*config, t.Sample(200000, 1000))
    old = call("context_budget_status", {})["budget_state"]
    assert old["action"] == "stop_retrieval"
    sync = call("context_budget_sync", {"capacity": 200000, "used": 1000,
                  "revision": old["revision"], "compacted": True})
    assert sync["budget_state"]["epoch"] == 1
    assert call("context_retrieve", {})["ok"]


def test_real_subprocess_publisher(config):
    output = subprocess.check_output([sys.executable, "-m", "vec2context.telemetry", "claude"],
                                     input=json.dumps(claude()).encode())
    assert b"10600/200000" in output
    assert b"DO NOT READ" not in config[0].read_bytes()
    assert call("context_budget_status", {})["budget_state"]["reported_used"] == 10600
    wrong = dict(claude(), session_id="other")
    subprocess.check_output([sys.executable, "-m", "vec2context.telemetry", "claude"],
                            input=json.dumps(wrong).encode())
    assert t.read(*config)[1].used == 10600


def test_session_change_isolation(config, monkeypatch):
    t.publish(*config, t.Sample(200000, 200000))
    assert not call("context_retrieve", {})["ok"]
    monkeypatch.setenv("VEC_TELEMETRY_SESSION", "session-b")
    assert not call("context_retrieve", {})["ok"]
    t.publish(config[0], "session-b", t.Sample(200000, 1000))
    assert call("context_budget_status", {})["budget_state"]["reported_used"] == 1000


def test_malformed_same_session_invalidates_previous(config):
    t.publish(*config, t.Sample(200000, 1000))
    subprocess.check_output([sys.executable, "-m", "vec2context.telemetry", "claude"],
                            input=json.dumps(claude(True)).encode())
    assert t.read(*config) is None
    assert not call("context_retrieve", {})["ok"]


def test_dynamic_output_high_water_mark(config, monkeypatch):
    monkeypatch.setenv("VEC_DYNAMIC_RESERVE", "1")
    event = claude()
    event["context_window"]["current_usage"]["output_tokens"] = 8000
    t.publish(*config, t.claude_sample(event, "session-a"))
    state = call("context_budget_status", {})["budget_state"]
    assert state["reserve"] == 10000
    t.publish(*config, t.codex_sample(codex(), "session-a"))
    assert call("context_budget_status", {})["budget_state"]["reserve"] == 10000
    assert t.read(*config)[1].output == 500
    manager = BudgetManager()
    manager.observe(1, t.Sample(2048, 1900, 1800))
    assert manager.reserve == 1024
    assert manager.item_budget() == 0


def test_realistic_gateway_mismatch(config, monkeypatch):
    payload = claude(2305)
    payload["context_window"]["context_window_size"] = 1_000_000
    t.publish(*config, t.claude_sample(payload, "session-a"))
    monkeypatch.setenv("VEC_CONTEXT_CEILING", "4096")
    assert t.read(*config)[1] == t.Sample(4096, 2905)
    assert not call("context_retrieve", {})["ok"]
    state = call("context_budget_status", {})["budget_state"]
    assert state["capacity"] == 4096 and state["action"] == "stop_retrieval"
    with pytest.raises(ValueError):
        call("context_budget_sync", dict(capacity=1_000_000, used=3000, revision=state["revision"]))
    assert t.codex_sample(codex(), "session-a") == t.Sample(4096, 4096)
    monkeypatch.setenv("VEC_CONTEXT_CEILING", "invalid")
    assert t.read(*config) is None
    assert not call("context_retrieve", {})["ok"]


def test_host_can_resync_without_unlocking_content(config):
    from vec2context.budget_client import BudgetClient

    bridge = BudgetClient(call, lambda: (200000, 12000))
    assert bridge.synchronize()["ok"]
    assert not call("context_retrieve", {})["ok"]
    status = call("context_budget_status", {})
    assert status["telemetry_available"] is False
    assert status["budget_state"]["action"] == "stop_retrieval"
    revision = status["budget_state"]["revision"]
    assert not call("context_retrieve", {})["ok"]
    with pytest.raises(ValueError):
        call("context_budget_sync", dict(capacity=200000, used=13000, revision=revision))
    assert bridge.synchronize(compacted=True, measurement=(200000, 2000))["ok"]
    assert not call("context_retrieve", {})["ok"]
    t.publish(*config, t.Sample(200000, 2100))
    assert call("context_retrieve", {})["ok"]
