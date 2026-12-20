from uuid import uuid4

import pytest

from vec2context import call, safe
from vec2context.budget_client import BudgetClient
from vec2context.compaction import CompactionCoordinator
from vec2context.store import Vault, dump
from vec2context.retrieval import tokens


@pytest.fixture(autouse=True)
def scope(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "compaction-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    monkeypatch.delenv("VEC_TELEMETRY_FILE", raising=False)
    monkeypatch.delenv("VEC_TELEMETRY_SESSION", raising=False)


def draft(content="Finish tests of the SQLite deployment today."):
    return dict(title="Current work", content=content, source="explicit review", evidence=["synthetic fixture"])


def save(**fields):
    return call("context_checkpoint", dict(draft(), operation=uuid4().hex, **fields))["items"][0]["id"]


def test_idempotent_save_and_changed_title():
    operation = uuid4().hex
    args = dict(draft(), operation=operation)
    first = call("context_checkpoint", args)
    assert call("context_checkpoint", args)["items"] == first["items"]
    assert not safe("context_checkpoint", dict(args, content="Another checkpoint body."))["ok"]
    later = call("context_checkpoint", dict(draft("New work after finishing the tests."), operation=uuid4().hex))
    assert later["items"][0]["id"] != first["items"][0]["id"]
    assert len(list(Vault().root.glob("*.md"))) == 2


def test_checkpoint_survives_broken_index():
    vault = Vault()
    (vault.root / "index.sqlite").write_bytes(b"bad index")
    key = save()
    assert call("context_resume", {"id": key})["items"][-1]["content"] == draft()["content"]
    assert call("memory_reindex", {})["ok"]
    assert call("memory_get", {"id": key})["ok"]


def test_scope_and_invalid_level(monkeypatch):
    operation = uuid4().hex
    args = dict(draft(), operation=operation)
    a = call("context_checkpoint", args)["items"][0]["id"]
    assert not safe("context_checkpoint", dict(args, level=0))["ok"]
    monkeypatch.setenv("VEC_PROJECT", "another")
    b = call("context_checkpoint", args)["items"][0]["id"]
    assert a != b and not safe("context_resume", {"id": a})["ok"]


def test_exact_resume_with_critical_and_no_old_checkpoint():
    first = save()
    second = call("context_checkpoint", dict(draft("New deployment is ready for review."), operation=uuid4().hex))["items"][0]["id"]
    rule = call("memory_store", dict(draft("Never deploy without review from the maintainer."), title="Rule", level=0), True)["items"][0]["id"]
    result = call("context_resume", {"id": second, "budget": 800})
    assert [row["id"] for row in result["items"]] == [rule, second]
    assert first not in str(result)
    assert all("content" in row for row in result["items"])


def test_resume_budget_and_obsolete():
    key = call("context_checkpoint", dict(draft("Large checkpoint " * 200), operation=uuid4().hex))["items"][0]["id"]
    result = call("context_resume", {"id": key, "budget": 80})
    assert "content" not in result["items"][0] and "sin cuerpo" in result["message"]
    assert tokens(dump(result["items"])) <= 80
    assert not call("context_resume", {"id": key, "budget": 1})["ok"]
    call("memory_update", dict(draft("Large checkpoint " * 200), id=key, version=1, level=1, status="obsolete"), True)
    assert not safe("context_resume", {"id": key})["ok"]


def test_coordinator_success_and_no_duplicate_compaction():
    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]), deduplicate=True)
    bridge.synchronize()
    manager = CompactionCoordinator(bridge)
    plan = manager.prepare(draft())
    calls = []
    manager.request(lambda: calls.append("request"))
    with pytest.raises(RuntimeError):
        manager.request(lambda: calls.append("request again"))
    with pytest.raises(ValueError):
        manager.finish(succeeded=True)
    used[0] = 20000
    result = manager.finish(succeeded=True, fresh_sample=True)
    assert result["items"][-1]["id"] == plan.checkpoint_id
    assert plan.state == "restored" and calls == ["request"]
    with pytest.raises(RuntimeError):
        manager.finish(succeeded=True, fresh_sample=True)


@pytest.mark.parametrize("succeeded,after,expected", [(False, 10000, "failed"), (True, 190000, "ineffective"), (True, 195000, "ineffective")])
def test_failed_or_ineffective_does_not_refill(succeeded, after, expected):
    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())
    coordinator.request(lambda: None)
    used[0] = after
    assert coordinator.finish(succeeded=succeeded, fresh_sample=True) is None
    assert plan.state == expected
    assert call("context_budget_status", {})["budget_state"]["epoch"] == 0
    assert (Vault().root / (plan.checkpoint_id + ".md")).exists()


def test_transport_error_no_replay():
    bridge = BudgetClient(call, lambda: (200000, 190000))
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())

    def fail():
        raise TimeoutError

    with pytest.raises(TimeoutError):
        coordinator.request(fail)
    assert plan.state == "uncertain"
    with pytest.raises(RuntimeError):
        coordinator.request(lambda: None)


def test_full_context_checkpoint_write_but_resume_blocked():
    call("context_budget_sync", {"capacity": 200000, "used": 200000})
    key = save()
    assert not call("context_resume", {"id": key})["ok"]


def test_shared_hnsw_reuses_across_connections_and_invalidates(tmp_path):
    import sqlite3
    from contextlib import closing
    from vec2context.experimental_vectors import HNSWVectors
    from vec2context import experimental_vectors as ann
    from vec2context.retrieval import _hash_embedding

    pytest.importorskip("catboost")
    path = tmp_path / "vectors.sqlite"
    query = _hash_embedding("unique target for test")
    with closing(sqlite3.connect(path)) as db, db:
        adapter = HNSWVectors(db, minimum=4, shared=True)
        for i in range(20):
            adapter.put(str(i), 2, _hash_embedding(f"other note {i}"), 0)
        adapter.put("target", 2, query, 0)
    with closing(sqlite3.connect(path)) as db:
        adapter = HNSWVectors(db, minimum=4, shared=True)
        assert adapter.nearest(query, None, 3)[0][0] == "target"
        graph = ann._shared_graph
    with closing(sqlite3.connect(path)) as db:
        adapter = HNSWVectors(db, minimum=4, shared=True)
        assert adapter.nearest(query, None, 3)[0][0] == "target"
        assert ann._shared_graph is graph
        # Rollback must not publish a graph that contains uncommitted changes.
        adapter.delete("target")
        assert all(row[0] != "target" for row in adapter.nearest(query, None, 3))
        db.rollback()
        assert adapter.nearest(query, None, 3)[0][0] == "target"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM embeddings WHERE id='target'")
    with closing(sqlite3.connect(path)) as db:
        adapter = HNSWVectors(db, minimum=4, shared=True)
        assert all(row[0] != "target" for row in adapter.nearest(query, None, 3))
        assert ann._shared_graph is not graph
    old = ann._shared_graph
    path.unlink()
    with closing(sqlite3.connect(path)) as db, db:
        adapter = HNSWVectors(db, minimum=4, shared=True)
        db.commit()
        assert not adapter.nearest(query, None, 3)
        assert ann._shared_graph is not old
    ann.drop_shared()


def test_compaction_id_cannot_rebase_twice():
    operation = uuid4().hex
    initial = call("context_budget_sync", {"capacity": 200000, "used": 180000})["budget_state"]
    report = {"capacity": 200000, "used": 1000, "compacted": True, "compaction_id": operation}
    result = call("context_budget_sync", dict(report, revision=initial["revision"]))
    assert result["budget_state"]["epoch"] == 1
    assert not safe("context_budget_sync", dict(report, revision=result["budget_state"]["revision"]))["ok"]
    assert call("context_budget_status", {})["budget_state"]["epoch"] == 1


def test_codex_events_require_completion_and_fresh_sample():
    from vec2context.codex_compaction import CodexCompaction

    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())
    requests = []
    adapter = CodexCompaction(coordinator, "thread-a", lambda method, args: requests.append((method, args)))
    adapter.start()
    assert requests == [("thread/compact/start", {"threadId": "thread-a"})]
    assert adapter.finish() is None
    item = {"id": "compact-1", "type": "contextCompaction"}
    for method in ("item/started", "item/completed"):
        adapter.event({"method": method, "params": {"threadId": "thread-a", "turnId": "turn-a", "item": item}})
    assert adapter.finish() is None
    adapter.event({"method": "turn/completed", "params": {"threadId": "thread-a", "turn": {"id": "turn-a", "status": "completed"}}})
    assert adapter.finish() is None
    used[0] = 20000
    event = {"method": "thread/tokenUsage/updated", "params": {"threadId": "thread-b", "turnId": "turn-a", "tokenUsage": {"modelContextWindow": 200000, "last": {"totalTokens": 20000, "inputTokens": 19000, "outputTokens": 1000}}}}
    adapter.event(event)
    assert adapter.finish() is None
    event["params"]["threadId"] = "thread-a"
    adapter.event(event)
    assert adapter.finish()["items"][-1]["id"] == plan.checkpoint_id
    assert plan.state == "restored"


def test_reconcile_lost_rebase_acknowledgement():
    used = [190000]
    lost = [False]

    def invoke(tool, args):
        result = call(tool, args)
        if tool == "context_budget_sync" and args.get("compacted") and not lost[0]:
            lost[0] = True
            raise TimeoutError("synthetic lost response")
        return result

    bridge = BudgetClient(invoke, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())
    coordinator.request(lambda: None)
    used[0] = 20000
    with pytest.raises(TimeoutError):
        coordinator.finish(succeeded=True, fresh_sample=True)
    assert plan.state == "rebase_uncertain"
    assert coordinator.reconcile()["items"][-1]["id"] == plan.checkpoint_id
    assert plan.state == "restored"
    assert call("context_budget_status", {})["budget_state"]["epoch"] == 1


@pytest.mark.parametrize("name", ["events.jsonl", "grant", "index.sqlite", "0" * 32 + ".json"])
def test_nonregular_vault_entries_rejected(name):
    import os

    os.mkfifo(Vault().root / name)
    assert not safe("context_checkpoint", dict(draft(), operation=uuid4().hex))["ok"]


def test_optional_backend_in_real_vault_lifecycle(monkeypatch):
    from vec2context.experimental_vectors import HNSWVectors

    pytest.importorskip("catboost")
    monkeypatch.setenv("VEC_VECTOR_BACKEND", "hnsw")
    key = save()
    with Vault().open() as v:
        assert isinstance(v.index.vectors, HNSWVectors)
    assert call("memory_search", {"query": "SQLite"})["items"][0]["id"] == key
    monkeypatch.setenv("VEC_VECTOR_BACKEND", "exact")
    assert call("memory_search", {"query": "SQLite"})["items"][0]["id"] == key


def test_claude_live_hook_adapter_ignores_summary_and_zero_usage():
    from vec2context.claude_compaction import ClaudeCompaction

    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())
    adapter = ClaudeCompaction(coordinator, "session-a")
    post = {"session_id": "session-a", "hook_event_name": "PostCompact", "compact_summary": "not persisted"}
    adapter.hook(post)
    assert not adapter.post
    adapter.hook({"session_id": "foreign", "hook_event_name": "PreCompact"})
    assert plan.state == "prepared"
    adapter.hook({"session_id": "session-a", "hook_event_name": "PreCompact"})
    assert plan.state == "requested"
    adapter.hook(post)
    assert adapter.finish() is None
    payload = {"session_id": "session-a", "context_window": {"context_window_size": 200000, "current_usage": None}}
    adapter.usage(payload)
    assert adapter.finish() is None
    payload["context_window"]["current_usage"] = dict(input_tokens=19000, output_tokens=1000, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    adapter.usage(payload)
    assert adapter.finish() is None  # Host has not yet acknowledged fresh usage.
    used[0] = 20000
    assert adapter.finish()["items"][-1]["id"] == plan.checkpoint_id
    assert plan.state == "restored"
    assert "not persisted" not in (Vault().root / (plan.checkpoint_id + ".md")).read_text()


def test_actual_vault_reuses_graph_and_switches_to_exact(monkeypatch):
    from vec2context.store import Draft, Record, stamp
    from vec2context import experimental_vectors as ann

    pytest.importorskip("catboost")
    monkeypatch.setenv("VEC_VECTOR_BACKEND", "hnsw")
    vault = Vault()
    now = stamp()
    with vault.open(index=False):
        for i in range(270):
            note = Draft(title=f"topic {i}", content=f"Synthetic unique marker{i} SQLite testing.", source="fixture", evidence=["fixture"])
            vault.save(Record(**note.model_dump(), user=vault.user, project=vault.project,
                              id=f"{i:032x}", version=1, created=now, updated=now))
    call("memory_stats", {})
    call("memory_search", {"query": "marker100"})
    graph = ann._shared_graph
    assert graph is not None and graph[1] is not None
    call("memory_search", {"query": "marker200"})
    assert ann._shared_graph is graph
    monkeypatch.setenv("VEC_VECTOR_BACKEND", "exact")
    assert call("memory_search", {"query": "marker100"})["ok"]
    assert ann._shared_graph is None


def test_long_rule_is_whole_or_explicitly_incomplete():
    from vec2context.orchestrator import format_selection
    from vec2context.progressive import progressive_retrieve

    body = "Deployment review required. " * 14 + "Exception: emergency rollback only."
    rule = call("memory_store", dict(draft(body), title="Rollback", level=0), True)["items"][0]["id"]
    whole = call("context_retrieve", dict(query="deployment", budget=800))
    row = whole["items"][0]
    assert row["id"] == rule and row.get("content", row.get("summary")) == body
    partial = call("context_retrieve", dict(query="deployment", budget=120))
    assert partial["priority_complete"] is False
    assert "summary" not in partial["items"][0] and not format_selection(partial)
    result, trace = progressive_retrieve("deployment", "deployment", lambda *_: pytest.fail(),
                                         initial_result=partial)
    assert result["abstained"] and trace.stop_reason == "priority_incomplete"


def test_omitted_rule_blocks_resume_until_retry():
    used = [190000]
    bridge = BudgetClient(call, lambda: (200000, used[0]))
    bridge.synchronize()
    coordinator = CompactionCoordinator(bridge)
    plan = coordinator.prepare(draft())
    call("memory_store", dict(draft("Require approval before release. " * 30),
                              title="Policy", level=0), True)
    coordinator.request(lambda: None)
    used[0] = 10000
    result = coordinator.finish(succeeded=True, fresh_sample=True, budget=200)
    assert result["priority_complete"] is False and plan.state == "rebased"
    assert coordinator.resume(budget=1000)["priority_complete"] is True
    assert plan.state == "restored"
