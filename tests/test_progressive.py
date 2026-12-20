"""Tests for progressive multi-round retrieval, pinning, cycle guard, and abstention."""

import pytest

from vec2context import safe
from vec2context.progressive import (
    assess_sufficiency,
    enabled,
    extract_identifiers,
    progressive_retrieve,
)
from vec2context.store import Record, Vault, stamp


@pytest.fixture(autouse=True)
def scope(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", str(tmp_path / "project"))
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "core")
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "off")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    monkeypatch.delenv("VEC_PROGRESSIVE_RETRIEVAL", raising=False)


def _save(title, content, *, level=2, relations=None, key=None, status="active"):
    import hashlib

    note_id = key or hashlib.sha256((title + content).encode()).hexdigest()[:32]
    with Vault().open(index=False) as v:
        now = stamp()
        v.save(
            Record(
                id=note_id,
                user=v.user,
                project=v.project,
                title=title,
                content=content,
                source="tests#progressive",
                evidence=["synthetic"],
                validation="user",
                level=level,
                status=status,
                relations=relations or [],
                created=now,
                updated=now,
                version=1,
            )
        )
    return note_id


def test_identifier_extraction_and_flag(monkeypatch):
    assert extract_identifiers("Complete function can_release(failed_checks) in solution.py") == [
        "can_release",
        "failed_checks",
    ]
    assert not enabled()
    monkeypatch.setenv("VEC_PROGRESSIVE_RETRIEVAL", "on")
    assert enabled()
    monkeypatch.setenv("VEC_PROGRESSIVE_RETRIEVAL", "bad")
    with pytest.raises(ValueError):
        enabled()


def test_progressive_follows_relations_and_preserves_pinned_l0():
    l0_id = _save("Global rule", "Always reject negative input counts across all endpoints.", level=0)
    bound_id = _save("Invalid input rule", "A negative number of failed checks is invalid and must block release.")
    main_id = _save(
        "Deployment release policy",
        "At most 2 optional checks may fail before a release is blocked.",
        relations=[bound_id],
    )
    # Query misses bound_id lexically on round 1 with limit=1; progressive must follow
    # the relation AND keep L0 pinned without evicting it.
    result, trace = progressive_retrieve(
        "Implement can_release(failed_checks)",
        "release policy",
        safe,
        budget=450,
        max_budget=900,
        limit=2,
        max_rounds=3,
    )
    assert result["ok"] and not result["abstained"]
    ids = {row["id"] for row in result["items"]}
    assert l0_id in ids
    assert main_id in ids
    assert bound_id in ids
    assert l0_id in trace.pinned_ids


def test_progressive_abstains_on_unrelated_query():
    _save("Auth policy", "Session lifetime is 10 seconds.")
    result, trace = progressive_retrieve(
        "What is the lunar tide schedule in Tokyo?",
        "lunar tide tokyo",
        safe,
        budget=400,
        max_rounds=3,
    )
    assert result["abstained"] is True
    assert result["items"] == []
    assert trace.stop_reason == "abstain"


def test_progressive_prevents_cycles_and_detects_gaps():
    assert "empty_results" in assess_sufficiency("Implement session_valid(age)", [])
    # Repeated identical reformulations must not exceed max_rounds.
    calls = []

    def fake_invoke(name, args):
        calls.append((name, args.get("query")))
        return {"ok": True, "message": "ok", "items": []}

    result, trace = progressive_retrieve("Implement retry_delay(attempt)", "retry", fake_invoke, max_rounds=3)
    assert trace.rounds <= 3
    assert result["abstained"]


@pytest.mark.parametrize("state", ["source_changed", "expired", "disputed", "policy_unavailable"])
def test_progressive_never_rehydrates_withheld_content(state):
    def invoke(tool, args):
        assert tool == "context_retrieve"
        return dict(ok=True, items=[dict(id="x", level=0, review=state, version=2)])
    result, trace = progressive_retrieve("session", "session", invoke)
    assert trace.abstained and trace.stop_reason == "review_required"
    assert "content" not in result["items"][0]


def test_progressive_limits_graph_work_and_skips_obsolete_links():
    calls = []
    root = dict(id="a", level=0, content="session", relations=["b", "old", "old"])
    def invoke(tool, args):
        assert tool == "memory_get"
        key = args["id"]
        calls.append(key)
        return dict(ok=True, items=[dict(id=key, content="session", relations=["a", "c"],
                                         status="active" if key != "old" else "superseded")])
    result, trace = progressive_retrieve("session", "session", invoke, min_items=1,
                                        initial_result=dict(ok=True, items=[root]))
    assert calls == ["b", "old", "c"]
    assert [r["id"] for r in result["items"]] == ["a", "b", "c"]
    assert trace.relations_followed == 2


def test_large_summary_upgrade_does_not_displace_pinned_rules():
    rows = [dict(id=i, summary="login á", version=1, level=0) for i in "ab"]
    def invoke(tool, args):
        assert args["version"] == 1
        return dict(ok=True, items=[dict(id=args["id"], version=1, content="login"*100, status="active")])
    result, trace = progressive_retrieve("login", "login", invoke, budget=90,
                                        initial_result=dict(ok=True, items=rows))
    assert result["items"] == rows
    assert not trace.expanded_fragments


def test_transport_failure_is_not_an_empty_search():
    result, trace = progressive_retrieve("login", "login", lambda *_: {"ok": False})
    assert not result["ok"] and trace.search_errors == 1 and trace.stop_reason == "search_failed"


def test_pending_review_stops_before_expansion():
    calls = []
    def invoke(name, args):
        calls.append(name)
        return dict(ok=True, items=[dict(id="x", status="active", review="current", content="login")])

    row = dict(id="x", review="review_requested", summary="login")
    result, trace = progressive_retrieve("login", "login", invoke,
                                        initial_result=dict(ok=True, items=[row]))
    assert result["abstained"] and trace.stop_reason == "review_required"
    assert calls == []


def test_failed_reformulation_does_not_approve_partial_evidence():
    initial = dict(ok=True, items=[dict(id="x", content="login")])
    result, trace = progressive_retrieve("login", "login", lambda *_: dict(ok=False),
                                        initial_result=initial)
    assert trace.rounds == 2 and trace.stop_reason == "search_failed"
    assert not result["ok"] and result["abstained"] and not result["items"]


def test_review_during_summary_upgrade_invalidates_old_summary():
    def invoke(name, args):
        assert name == "memory_get"
        return dict(ok=True, items=[dict(id="x", status="active", review="disputed")])

    initial = dict(ok=True, items=[dict(id="x", summary="login")])
    result, trace = progressive_retrieve("login", "login", invoke, initial_result=initial)
    assert result["abstained"] and trace.stop_reason == "review_required"
    assert result["items"] == []


def test_priority_handle_cannot_pass_as_evidence():
    initial = dict(ok=True, items=[dict(id="x", level=0, content="a"*1000),
                                   dict(id="y", content="login policy")])
    result, trace = progressive_retrieve("login", "login", lambda *_: pytest.fail(),
                                        initial_result=initial, budget=80)
    assert trace.stop_reason == "priority_incomplete"
    assert result["abstained"] and not result["items"]
