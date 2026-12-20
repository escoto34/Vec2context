import json
from uuid import uuid4

import pytest

from vec2context import call, safe
from vec2context.api import TOOLS
from vec2context.budget import BudgetManager, BudgetReport, cost, default_reserve
from vec2context.budget_client import BudgetClient
from vec2context.compaction import CompactionCoordinator
from vec2context.profiles import ToolSurface
from vec2context.retrieval import tokens
from vec2context.store import Vault, dump
from vec2context.telemetry import Sample


@pytest.fixture(autouse=True)
def scope(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "model-profiles")
    for name in ("VEC_E5_DIR", "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION",
                 "VEC_MCP_PROFILE", "VEC_MCP_HOST_CONTROL"):
        monkeypatch.delenv(name, raising=False)


def fact(**kwargs):
    return dict(title="SQLite policy", content="SQLite uses WAL for local testing.",
                source="tests#fixture", evidence=["synthetic test"], **kwargs)


def test_catalog_profiles_and_enforcement():
    compact = ToolSurface("compact")
    standard = ToolSurface("standard")
    advanced = ToolSurface("advanced")
    assert len(compact.tools) == 5
    assert len(standard.tools) == 12
    assert set(advanced.tools) == set(TOOLS) - {"context_budget_sync"}
    for surface in (compact, standard, advanced):
        assert not surface.invoke("context_budget_sync", {"capacity": 1000000, "used": 0}, safe)["ok"]
        assert all(spec["inputSchema"]["additionalProperties"] is False for spec in surface.catalog())
    assert "context_budget_sync" in ToolSurface("compact", True).tools
    assert not compact.invoke("memory_delete", {"id": "a" * 32}, safe)["ok"]
    assert not compact.invoke("memory_store", fact(level=0), safe)["ok"]
    assert not compact.invoke("context_retrieve", {"budget": 1025}, safe)["ok"]
    assert not compact.invoke("context_retrieve", {"budget": "320"}, safe)["ok"]


def test_catalog_cached_and_not_mutable():
    surface = ToolSurface("compact")
    expected = surface.catalog()
    copy = surface.catalog()
    copy[0]["inputSchema"]["properties"].clear()
    assert surface.catalog() == expected
    assert len(json.dumps(expected)) < len(json.dumps(ToolSurface("advanced").catalog()))


@pytest.mark.parametrize("capacity", [1024, 2048, 4096, 8192, 32768, 200000, 1000000])
def test_adaptive_reserve(capacity):
    m = BudgetManager()
    m.sync(BudgetReport(capacity=capacity, used=0))
    assert m.reserve == default_reserve(capacity)
    assert m.remaining > 0 and m.item_budget() > 0
    assert m.observe(1, Sample(capacity, capacity))
    assert m.item_budget() == 0


def test_small_window_telemetry_and_explicit_reserve():
    m = BudgetManager()
    assert m.observe(1, Sample(2048, 0))
    assert m.reserve == 512 and m.item_budget() > 0
    assert m.observe(2, Sample(1024, 0))
    assert m.reserve == 256
    m = BudgetManager()
    m.sync(BudgetReport(capacity=8192, used=0, reserve=2048))
    assert m.observe(1, Sample(4096, 0))
    assert m.reserve == 2048


def test_compact_roundtrip_provenance():
    surface = ToolSurface("compact")
    stored = surface.invoke("memory_store", fact(), safe)
    assert stored["ok"]
    key = stored["items"][0]["id"]
    result = surface.invoke("context_retrieve", {"query": "SQLite"}, safe)
    row = result["items"][0]
    assert row["id"] == key and row["validation"] == "inference" and row["source"] == "tests#fixture"
    result = surface.invoke("memory_get", {"id": key}, safe)
    assert result["items"][0]["content"] == fact()["content"]
    assert "next_offset" not in result["items"][0]


def test_paging_unicode_exact_and_version_guard():
    surface = ToolSurface("compact")
    content = "SQLite migración 🧪 \\ \" párrafo con salto\n" * 120
    data = fact()
    data.update(content=content)
    key = surface.invoke("memory_store", data, safe)["items"][0]["id"]
    args = {"id": key, "budget": 140}
    pieces = []
    while True:
        result = surface.invoke("memory_get", args, safe)
        assert result["ok"], result
        assert tokens(dump(result["items"])) <= 140
        row = result["items"][0]
        pieces.append(row["content"])
        if "next_offset" not in row:
            break
        assert row["next_offset"] > args.get("offset", 0)
        args.update(offset=row["next_offset"], version=row["version"])
        assert len(pieces) < 120
    assert "".join(pieces) == content.strip()
    with Vault().open(index=False) as v:
        assert v.docs[key].uses == 1
    assert not surface.invoke("memory_get", {"id": key, "offset": 1}, safe)["ok"]
    assert not surface.invoke("memory_get", {"id": key, "budget": 1}, safe)["ok"]
    assert call("memory_update", dict(data, id=key, version=1), True)["ok"]
    assert not surface.invoke("memory_get", {"id": key, "offset": 1, "version": 1}, safe)["ok"]


def test_checkpoint_retry_and_recovery():
    surface = ToolSurface("compact")
    first = surface.invoke("context_checkpoint", fact(), safe)
    second = surface.invoke("context_checkpoint", fact(), safe)
    assert first["ok"] and second["ok"]
    assert first["items"][0]["id"] == second["items"][0]["id"]
    result = surface.invoke("context_resume", {"id": first["items"][0]["id"]}, safe)
    assert result["ok"] and result["items"][-1]["content"] == fact()["content"]


def test_metadata_reads_without_index():
    key = call("memory_store", fact())["items"][0]["id"]
    path = Vault().root / "index.sqlite"
    path.write_bytes(b"broken")
    for name, args in [("memory_get", {"id": key}), ("memory_evidence", {"id": key}),
                       ("memory_conflicts", {}), ("memory_consolidate", {}), ("skill_list", {})]:
        assert call(name, args)["ok"]
    assert path.read_bytes() == b"broken"
    assert call("memory_reindex", {})["ok"]


def test_zero_read_skips_vault(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("zero budget must not open vault")
    monkeypatch.setattr(Vault, "open", forbidden)
    assert not safe("memory_get", {"id": "0" * 32, "budget": 0})["ok"]


def test_fit_preserves_incomplete_critical_warning():
    m = BudgetManager()
    m.sync(BudgetReport(capacity=2048, used=0, reserve=512))
    result = {"ok": True, "message": "reglas L0 incompletas: 1",
              "items": [{"id": "a" * 32, "content": "x" * 5000}]}
    fitted = m.fit("context_resume", result)
    assert not fitted["ok"] and "reglas L0 incompletas" in fitted["message"]
    assert cost(fitted) <= m.remaining


def test_compaction_adapter_reused_twice():
    from vec2context.claude_compaction import ClaudeCompaction

    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    adapter = ClaudeCompaction(coordinator, "session-a")
    for iteration in range(2):
        used[0] = 190000
        plan = coordinator.prepare(fact(), operation=uuid4().hex)
        assert adapter.finish() is None
        for name in ("PreCompact", "PostCompact"):
            adapter.hook({"hook_event_name": name, "session_id": "session-a"})
        used[0] = 20000
        adapter.usage({"session_id": "session-a", "context_window": {
            "context_window_size": 200000, "current_usage": {
                "input_tokens": 19000, "output_tokens": 1000,
                "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}})
        result = adapter.finish()
        assert result["items"][-1]["id"] == plan.checkpoint_id
        assert plan.state == "restored"
        assert call("context_budget_status", {})["budget_state"]["epoch"] == iteration + 1


def test_codex_adapter_reused_twice():
    from vec2context.codex_compaction import CodexCompaction

    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    adapter = CodexCompaction(coordinator, "thread", lambda *_: None)
    for i in range(2):
        used[0] = 190000
        plan = coordinator.prepare(fact(), operation=uuid4().hex)
        adapter.start()
        assert adapter.finish() is None
        item = {"id": f"item-{i}", "type": "contextCompaction"}
        turn = f"turn-{i}"
        for method in ("item/started", "item/completed"):
            adapter.event({"method": method, "params": {"threadId": "thread", "turnId": turn, "item": item}})
        adapter.event({"method": "turn/completed", "params": {"threadId": "thread", "turn": {"id": turn, "status": "completed"}}})
        used[0] = 20000
        adapter.event({"method": "thread/tokenUsage/updated", "params": {"threadId": "thread", "turnId": turn,
            "tokenUsage": {"modelContextWindow": 200000, "last": {"totalTokens": 20000, "inputTokens": 19000, "outputTokens": 1000}}}})
        assert adapter.finish()["items"][-1]["id"] == plan.checkpoint_id
        assert plan.state == "restored"


def test_legacy_compaction_only_rebases_once():
    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    assert bridge.before_compaction(fact())["ok"]
    used[0] = 20000
    assert bridge.after_compaction(succeeded=True)["ok"]
    assert bridge.after_compaction(succeeded=True) is None


def test_compact_hooks_skip_expensive_audit_and_checkpoint_retry(monkeypatch):
    from vec2context import hooks

    monkeypatch.setenv("VEC_MCP_PROFILE", "compact")
    calls = []
    def operate(tool, **args):
        calls.append((tool, args))
        return call(tool, args)
    monkeypatch.setattr(hooks, "_operate", operate)
    assert hooks.codex({"hook_event_name": "Stop"}) is None
    assert hooks.codex({"hook_event_name": "PostToolUse", "tool_name": "mcp__vec2context__memory_store"}) is None
    assert not calls
    event = {"hook_event_name": "UserPromptSubmit", "session_id": "test-session",
             "prompt": "[checkpoint] Verify tests before deploying."}
    for _ in range(2):
        assert hooks.codex(event)["systemMessage"]
    assert calls[0] == calls[1]
    assert len(list(Vault().root.glob("*.md"))) == 1
    assert hooks.codex({"hook_event_name": "SessionStart"})["hookSpecificOutput"]
    assert calls[-1][1]["budget"] == 320


def test_same_completed_operation_cannot_start_new_compaction():
    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    op = uuid4().hex
    coordinator.prepare(fact(), operation=op)
    coordinator.request(lambda: None)
    used[0] = 20000
    assert coordinator.finish(succeeded=True, fresh_sample=True)["ok"]
    with pytest.raises(ValueError):
        coordinator.prepare(fact(), operation=op)


@pytest.mark.parametrize("limit,profile", [(5,"compact"), (11,"compact"), (12,"standard"), (22,"advanced")])
def test_auto_tool_limit(monkeypatch, limit, profile):
    monkeypatch.setenv("VEC_CLIENT_TOOL_LIMIT", str(limit))
    assert ToolSurface("auto").profile == profile
    monkeypatch.setenv("VEC_CLIENT_TOOL_LIMIT", "1")
    with pytest.raises(ValueError):
        ToolSurface("auto")


def test_tokenizer_from_launcher(monkeypatch, tmp_path):
    path = tmp_path / "tokenizer.json"
    monkeypatch.setenv("VEC_TOKENIZER_FILE", str(path))
    assert not safe("context_estimate_tokens", {"text": "unknown"})["ok"]
    pytest.importorskip("tokenizers")
    path.write_text(json.dumps({"version": "1.0", "model": {"type": "WordLevel",
        "vocab": {"abcdefghijk": 0}, "unk_token": "abcdefghijk"}}))
    assert call("context_estimate_tokens", {"text": "abcdefghijk"})["items"] == [{"count": 1}]
    assert tokens("abcdefghijk") == 4


def test_outer_fit_reports_lost_rule():
    m = BudgetManager()
    m.sync(BudgetReport(capacity=2048, used=0, reserve=512))
    rows = [dict(id="a"*32, level=0, content="x"*5000)]
    result = m.fit("context_retrieve", dict(ok=True, message="data", items=rows))
    assert not result["items"] and result["priority_complete"] is False
    for profile in ("compact", "standard", "advanced"):
        schema = ToolSurface(profile).output_schema("context_retrieve")
        assert "priority_complete" in schema["properties"]


def test_status_fields_only_on_relevant_tools():
    for profile in ("compact", "standard", "advanced"):
        for tool in ToolSurface(profile, host_control=True).catalog():
            fields = tool["outputSchema"]["properties"]
            assert ("priority_complete" in fields) == (tool["name"] in {"context_resume", "context_retrieve"})
            assert ("telemetry_available" in fields) == (tool["name"] in {"context_budget_status", "context_budget_sync"})
