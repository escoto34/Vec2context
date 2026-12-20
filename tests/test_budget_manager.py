from concurrent.futures import ThreadPoolExecutor

import pytest

from vec2context import call, safe
from vec2context.budget import BudgetManager, BudgetReport, cost
from vec2context.store import Vault


@pytest.fixture(autouse=True)
def scope(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "budget-tests")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)


def sync(used=0, capacity=200000, reserve=4096, **fields):
    return call("context_budget_sync", dict(used=used, capacity=capacity,
                                            reserve=reserve, **fields))["budget_state"]


def status():
    return call("context_budget_status", {})["budget_state"]


def save(level=2, **fields):
    return call("memory_store", dict(title="SQLite policy", level=level,
                content="SQLite database uses WAL with an explicit recovery procedure.",
                source="synthetic", evidence=["fixture"], **fields), confirmed=level == 0)["items"][0]["id"]


@pytest.mark.parametrize("used,action", [(0, "normal"), (69999, "normal"),
    (70000, "economy"), (84999, "economy"), (85000, "prepare_compaction"),
    (94999, "prepare_compaction"), (95000, "stop_retrieval"),
    (100000, "stop_retrieval")])
def test_policy_thresholds(used, action):
    m = BudgetManager()
    m.sync(BudgetReport(capacity=100000, used=used, reserve=0))
    assert m.action == action
    assert m.item_budget() == 0 if action == "stop_retrieval" else m.item_budget() > 0


def test_unconfigured_preserves_legacy():
    assert "budget_state" not in call("context_budget_status", {})
    assert call("context_retrieve", {})["ok"]


def test_full_skips_vault(monkeypatch):
    sync(used=1000000, capacity=1000000)

    def fail(*args, **kwargs):
        pytest.fail("full context must skip vault")

    monkeypatch.setattr(Vault, "open", fail)
    for tool, args in [("context_retrieve", {}), ("memory_search", {"query": "SQLite"}),
                       ("memory_get", {"id": "0" * 32}), ("memory_evidence", {"id": "0" * 32}),
                       ("memory_consolidate", {}), ("memory_consolidate", {"primary": None}), ("skill_list", {})]:
        result = call(tool, args)
        assert not result["ok"] and not result["items"]
    assert status()["remaining"] == 0


def test_empty_with_checkpoint():
    key = save(level=1)
    sync()
    assert call("context_retrieve", {})["items"][0]["id"] == key


def test_no_false_compaction_or_stale_revision():
    sync(used=100000)
    current = status()
    args = dict(capacity=200000, used=1000, reserve=4096)
    assert not safe("context_budget_sync", dict(args, revision=current["revision"]))["ok"]
    next_state = status()
    assert not safe("context_budget_sync", dict(args, revision=current["revision"], compacted=True))["ok"]
    new_state = status()
    assert new_state["epoch"] == 0 and new_state["accounted"] >= next_state["accounted"]
    resumed = sync(used=1000, revision=new_state["revision"], compacted=True)
    assert resumed["epoch"] == 1 and resumed["remaining"] > new_state["remaining"]


def test_replay_same_telemetry_cannot_refill():
    initial = sync(used=100000)
    result = safe("context_budget_sync", dict(capacity=200000, used=100000,
                 revision=initial["revision"]))
    assert not result["ok"]
    assert status()["accounted"] > initial["accounted"]


def test_new_telemetry_rebases_estimate():
    before = sync(used=10000)
    after = sync(used=12000, revision=before["revision"])
    assert after["reported_used"] == 12000 and after["epoch"] == 0


def test_reserve_and_cumulative_calls():
    key = save()
    before = sync(capacity=6000, reserve=2500)
    results = []
    for _ in range(20):
        results.append(call("memory_get", {"id": key}))
    assert any(r["items"] for r in results)
    assert not results[-1]["items"]
    assert status()["remaining"] == 0
    assert sum(cost(r) for r in results if r["items"]) <= before["remaining"]


def test_parallel_reads_cannot_overspend():
    key = save()
    before = sync(capacity=8000, reserve=3000)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: call("memory_get", {"id": key}), range(24)))
    assert sum(cost(r) for r in results if r["items"]) <= before["remaining"]
    assert not all(r["items"] for r in results)


def test_dedup_and_reset():
    key = save()
    sync(deduplicate=True)
    args = {"query": "SQLite"}
    assert call("memory_search", args)["items"][0]["id"] == key
    assert not call("memory_search", args)["items"]
    assert call("memory_search", dict(args, repeat=True))["items"]
    assert call("memory_get", {"id": key})["items"]
    before = status()
    sync(used=0, revision=before["revision"], compacted=True, deduplicate=True)
    assert call("memory_search", args)["items"]


def test_critical_not_suppressed():
    save(level=0)
    sync(deduplicate=True)
    assert call("context_retrieve", {})["items"]
    assert call("context_retrieve", {})["items"]


def test_scope_isolation(monkeypatch):
    sync()
    monkeypatch.setenv("VEC_PROJECT", "unrelated")
    assert "budget_state" not in call("context_budget_status", {})


def test_invalid_report_and_no_grants():
    for args in [dict(capacity=0, used=0), dict(capacity=100, used=101),
                 dict(capacity=100, used=0, reserve=101), dict(capacity=True, used=0)]:
        assert not safe("context_budget_sync", args)["ok"]
    assert not safe("context_budget_sync", dict(capacity=200000, used=0), grant=True)["ok"]


def test_writes_not_silently_blocked_by_full_context():
    sync(used=1000000, capacity=1000000)
    key = save(level=1)
    assert (Vault().root / (key + ".md")).is_file()


def test_oversized_evidence_is_not_returned():
    key = call("memory_store", dict(title="Long note", content="SQLite database " * 350,
               source="synthetic", evidence=["fixture"]))["items"][0]["id"]
    sync(capacity=2000, reserve=500)
    assert not call("memory_evidence", {"id": key})["items"]


def test_host_checkpoint_and_failed_compaction():
    from vec2context.budget_client import BudgetClient

    usage = [190000]
    bridge = BudgetClient(call, lambda: (200000, usage[0]))
    assert bridge.synchronize()["budget_state"]["action"] == "stop_retrieval"
    result = bridge.before_compaction(dict(title="Explicit checkpoint",
        content="Complete SQLite integration tests before deployment.",
        source="user review", evidence=["synthetic fixture"]))
    assert result["ok"]
    key = result["items"][0]["id"]
    assert bridge.after_compaction(succeeded=False) is None
    assert status()["epoch"] == 0
    usage[0] = 20000
    assert bridge.after_compaction(succeeded=True)["budget_state"]["epoch"] == 1
    assert call("context_retrieve", {})["items"][0]["id"] == key


def test_bridge_does_not_create_checkpoint_without_explicit_content():
    from vec2context.budget_client import BudgetClient

    bridge = BudgetClient(call, lambda: (200000, 0))
    assert bridge.before_compaction(None) is None
    assert call("memory_stats", {})["items"][0]["count"] == 0
    with pytest.raises(ValueError):
        bridge.before_compaction({"level": 0})


@pytest.mark.parametrize("tool", ["context_retrieve", "context_resume"])
def test_optional_remaining_after_response(tool):
    key = save(level=0)
    checkpoint = call("context_checkpoint", dict(operation="a" * 32, title="Checkpoint",
                      content="Restart SQLite replication.", source="test", evidence=["test"]))
    args = {} if tool == "context_retrieve" else {"id": checkpoint["items"][0]["id"]}
    request = dict(args, include_remaining=True)
    assert "remaining_estimate" not in call(tool, request)
    before = sync()
    plain = call(tool, args)
    assert "remaining_estimate" not in plain
    measured = call(tool, request)
    assert measured["items"] == plain["items"]
    assert measured["items"][0]["id"] == key
    expected = before["remaining"] - cost(plain) - cost(measured)
    assert 0 <= expected - measured["remaining_estimate"] <= 1


def test_estimate_does_not_displace_priority_or_exceed_room():
    m = BudgetManager(capacity=10000, used=0, reserve=0)
    result = {"ok": True, "message": "", "items": [{"level": 0, "content": "x"*500}]}
    m.reserve = m.capacity - cost(result)
    m.charge(result, include_remaining=True)
    assert "remaining_estimate" not in result
    assert result["items"][0]["level"] == 0
    assert m.remaining == 0


def test_estimate_profile_contract():
    from vec2context.profiles import ToolSurface

    for profile in ("compact", "standard", "advanced"):
        for spec in ToolSurface(profile).catalog():
            supported = profile != "compact" and spec["name"] in {"context_retrieve", "context_resume"}
            assert ("include_remaining" in spec["inputSchema"]["properties"]) == supported
            assert ("remaining_estimate" in spec["outputSchema"]["properties"]) == supported
    assert not safe("memory_search", {"query": "SQLite", "include_remaining": True})["ok"]


def test_estimate_mcp_permissions_and_saturation():
    from vec2context.profiles import ToolSurface

    sync()
    args = {"include_remaining": True}
    assert not ToolSurface("compact").invoke("context_retrieve", args, safe)["ok"]
    for profile in ("standard", "advanced"):
        result = ToolSurface(profile).invoke("context_retrieve", args, safe)
        assert result["ok"] and result["remaining_estimate"] > 0
    sync(used=195904, revision=status()["revision"])
    result = call("context_retrieve", args)
    assert not result["ok"] and "remaining_estimate" not in result
