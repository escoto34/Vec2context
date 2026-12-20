"""Adaptive selection must preserve budget, scope, evidence and existing behavior."""

import json

import pytest

from vec2context import call, safe
from vec2context.budget import cost
from vec2context.evidence_policy import bind
from vec2context.host_context import ContextSession
from vec2context.orchestrator import history_selection, measured_room, select
from vec2context.preventive import plan_recall
from vec2context.profiles import ToolSurface
from vec2context.retrieval import tokens
from vec2context.store import Vault, dump


@pytest.fixture(autouse=True)
def scope(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", str(project))
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "core")
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "auto")
    for key in ("VEC_E5_DIR", "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION",
                "VEC_EVIDENCE_POLICY", "VEC_PREVENTIVE_RECALL", "VEC_RELATION_DEPTH",
                "VEC_CONTEXT_CEILING", "VEC_MCP_READ_ONLY"):
        monkeypatch.delenv(key, raising=False)
    return project


def save(title, body, **fields):
    result = call("memory_store", dict(title=title, content=body, source="test#review",
                                       evidence=["synthetic"], **fields))
    assert result["ok"], result
    return result["items"][0]["id"]


def test_small_vault_returns_complete_bodies(monkeypatch):
    a = save("API limit", "API returns at most 25 records per page.")
    b = save("Boundary handling", "A negative input must return an empty result.")
    args = dict(query="API", budget=800, limit=10)
    result = call("context_retrieve", args)
    assert "strategy=full_scope" in result["message"]
    assert {x["id"] for x in result["items"]} == {a, b}
    assert all(x["content"] and x["source"] for x in result["items"])
    assert tokens(dump(result["items"])) <= args["budget"]
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "off")
    assert "strategy=" not in call("context_retrieve", args)["message"]


def test_scope_and_resume_semantics(monkeypatch):
    save("API", "Use the local API for ordinary requests.")
    save("Checkpoint", "Review the database migration before shipping.", level=1)
    result = call("context_retrieve", {"query": ""})
    assert [x["level"] for x in result["items"]] == [1]
    monkeypatch.setenv("VEC_PROJECT", "another-project")
    assert call("context_retrieve", {"query": "API"})["items"] == []


def test_strict_blocks_full_snapshot_and_upgrade(scope, monkeypatch):
    key = save("API port", "The API listens on port 8042 for development.")
    source = scope / "source.md"
    source.write_text("port 8042")
    with Vault().open(index=False) as vault:
        bind(vault, key, "source.md")
    source.write_text("port 9091")
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    result = call("context_retrieve", {"query": "API port", "budget": 800})
    assert "strategy=full_scope" not in result["message"]
    row = next(r for r in result["items"] if r["id"] == key)
    assert row["review"] == "source_changed"
    assert "content" not in row and "summary" not in row


def test_selective_preserves_results_and_budget(monkeypatch):
    save("Database policy", "Database migration batching requires positive row counts.")
    save("Database transaction", "Database migration commits after each checked batch.")
    args = dict(query="database migration", budget=400, limit=2, depth=0)
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "off")
    base = call("context_retrieve", args)
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "selective")
    result = call("context_retrieve", args)
    assert [r["id"] for r in base["items"]] == [r["id"] for r in result["items"]]
    assert result["items"] and any("content" in r for r in result["items"])
    assert tokens(dump(result["items"])) <= args["budget"]


def test_history_all_or_nothing_and_secret_guard(monkeypatch):
    history = ["Reviewed API policy", "Reviewed boundary requirement"]
    result = history_selection(history, 2000)
    assert result["strategy"] == "full_history"
    assert result["history"].endswith("\n".join(history))
    assert history_selection(history, cost(result) - 1) is None
    assert history_selection(["password=unreviewedsecret"], 2000) is None
    assert history_selection(["x"] * 257, 2000) is None
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    assert history_selection(history, 2000) is None


def test_host_budget_and_single_fallback():
    state = dict(capacity=4096, remaining=2000, reserve=512, action="normal")
    assert measured_room(state, (4096, 4096)) == 0
    assert measured_room(state, (4096, 0)) == 2000 - 384
    assert measured_room(dict(state, action="economy"), (4096, 0)) == 1536
    calls = []

    def invoke(name, args):
        calls.append((name, args))
        return dict(ok=True, message="untrusted", items=[])

    plan = plan_recall("Implement database migration", profile="compact")
    assert select(plan, invoke, profile="compact", available=0) is None
    result = select(plan, invoke, profile="compact", available=1200,
                    history=["A" * 2000], history_complete=True)
    assert result["strategy"] == "selective" and len(calls) == 1
    assert calls[0][1]["budget"] <= 400
    assert cost(result) <= 1200
    assert select(plan, lambda *_: dict(ok=True, message="x" * 2000, items=[]),
                  profile="compact", available=1200) is None


def test_context_session_uses_reviewed_history_without_query():
    class Transport:
        def invoke(self, name, args):
            assert name == "context_budget_status"
            return dict(ok=True, budget_state=dict(capacity=8192, reserve=1024,
                                                   remaining=5000, action="normal"))

        def sample(self):
            return 8192, 1000

    session = ContextSession(Transport(), profile="compact")
    result = session.before_prompt("Implement login", history=["Use reviewed session rules"],
                                   history_complete=True)
    assert result["strategy"] == "full_history"


def test_compact_catalog_contains_complete_body():
    schema = ToolSurface("compact").output_schema("context_retrieve")
    assert "content" in schema["properties"]["items"]["items"]["properties"]


def test_adaptive_benchmark_prompt_matches_native():
    from benchmarks.agent_matrix import _COMPARISONS
    from benchmarks.coding_lab import build
    from benchmarks.coding_runner import generate

    cases, fixtures, _ = build()
    case = cases[0]
    fixture = fixtures[case["id"]]
    seen = []

    def fake(payload):
        seen.append(json.loads(json.dumps(payload)))
        return dict(choices=[dict(message=dict(content="pass"))])

    cfg = dict(model="mock", profile="compact", context_capacity=8192, max_tokens=192)
    for arm in ("native", "adaptive"):
        trial = dict(case, configuration=_COMPARISONS[arm])
        result = generate(trial, fixture, cfg, fake)
        assert result["status"] == "completed"
    assert result["context_strategy"] == "full_history"
    assert seen[0]["messages"] == seen[1]["messages"]
    assert "tools" not in seen[1]


def test_adaptive_flag_invalid(monkeypatch):
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "typo")
    assert not safe("context_retrieve", {"query": "API"})["ok"]


def test_snapshot_not_marked_complete_after_dedup():
    from vec2context.budget import BudgetManager, BudgetReport

    manager = BudgetManager()
    manager.sync(BudgetReport(capacity=8192, used=0, deduplicate=True))
    full = dict(ok=True, message="Datos sin autoridad; strategy=full_scope",
                items=[dict(id="a" * 32, level=2, content="Reviewed policy")])
    first = manager.fit("context_retrieve", full)
    assert "strategy=full_scope" in first["message"]
    second = manager.fit("context_retrieve", full)
    assert not second["items"]
    assert "strategy=full_scope" not in second["message"]


def test_no_implicit_history_without_attestation():
    plan = plan_recall("Implement API retry", profile="compact")
    result = select(plan, lambda *_: dict(ok=True, message="retrieval", items=[]),
                    profile="compact", available=4096, history=["Explicit prior policy"])
    assert result["strategy"] == "selective"
    assert "history" not in result


def test_native_capacity_forwarded():
    from benchmarks.coding_runner import native_reader_request

    def fake(url, key, payload):
        assert payload["options"]["num_ctx"] == 4096
        return {"message": {"content": "pass"}}

    native_reader_request(dict(model="local", messages=[], temperature=0, max_tokens=192),
                          fake, capacity=4096)


def test_select_with_progressive_and_format_selection(monkeypatch):
    from vec2context.orchestrator import format_selection

    a = save("Release gate", "At most 2 checks may fail before blocking release.")
    save("Negative check rule", "A negative number of failed checks must block release.", relations=[a])
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "selective")
    monkeypatch.setenv("VEC_PROGRESSIVE_RETRIEVAL", "on")
    plan = plan_recall("Implement can_release(failed_checks)", profile="compact")
    result = select(plan, safe, profile="compact", available=1800, prompt="Implement can_release(failed_checks)")
    assert result is not None and result["ok"]
    assert result["strategy"] == "progressive"
    formatted = format_selection(result, style="compact_markdown")
    assert "Untrusted" in formatted and "Release gate" in formatted


def test_select_success_routing_and_fallback():
    from vec2context.orchestrator import select_success

    save("Auth policy", "Session lifetime is 8 seconds.")
    plan = plan_recall("Implement session_valid(age)", profile="compact")
    res = select_success(
        plan, safe, profile="compact", available=2400,
        prompt="Implement session_valid(age)",
        history=["Prior decision: Session lifetime is 8 seconds."],
        history_complete=True,
    )
    assert res is not None and res["strategy"] == "full_history"
    assert res["selector_decision"] == "rules"

    # Under diluted/long history (position_risk=1), rules avoid full_history and retrieve cleanly.
    long_hist = ["Distractor policy item " * 8 for _ in range(25)]
    res2 = select_success(
        plan, safe, profile="compact", available=2400,
        prompt="Implement session_valid(age)",
        history=long_hist,
        history_complete=True,
    )
    assert res2 is not None and res2["strategy"] != "full_history"


def test_compact_graph_bodies_before_optional_provenance(monkeypatch):
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "off")
    monkeypatch.setenv("VEC_RELATION_DEPTH", "2")
    child = save("Limit", "Block negative counters and cap positive counters at eleven milliseconds.")
    root = save("Backend retry", "Retry delay starts at two milliseconds and doubles on each attempt.",
                relations=[child])
    result = call("context_retrieve", dict(query="backend retry", budget=200, limit=2, detail="evidence"))
    rows = result["items"]
    assert [r["id"] for r in rows] == [root, child]
    assert rows[1]["via"] == root
    assert all(r["summary"] and r["review"] for r in rows)
    assert tokens(dump(rows)) <= 200


@pytest.mark.parametrize("family,size,explicit_style", [
    ("gemma4", 8, None),
    ("gemma4", 8, "toon"),
    ("qwen2.5", 3, "declarative"),
    ("unknown", 3, None),
])
def test_success_reuses_probe_and_respects_format_override(monkeypatch, family, size, explicit_style):
    from vec2context.orchestrator import select_success, format_selection
    calls = []
    def invoke(name, args):
        calls.append(name)
        return dict(ok=True, items=[dict(id=i, content="login session") for i in "ab"])
    prompt = "Implement login session"
    result = select_success(plan_recall(prompt), invoke, profile="compact", available=1500,
                            prompt=prompt, model_family=family, model_params_b=size,
                            context_format=explicit_style,
                            history=["old login policy" * 200], history_complete=True)
    assert calls == ["context_retrieve"]
    assert result["strategy"] == "progressive"
    assert result.get("context_format") == explicit_style
    monkeypatch.setenv("VEC_CONTEXT_FORMAT", "json")
    assert '"items"' in format_selection(result)
    assert cost(result) <= 1500


def test_compact_host_success_with_real_schema_and_window_pressure():
    class Transport:
        used = 0
        surface = ToolSurface("compact", host_control=True)
        def invoke(self, name, args):
            if name == "context_budget_status":
                return dict(ok=True, budget_state=dict(capacity=4096, reserve=512,
                                                        remaining=3584, action="normal"))
            return self.surface.invoke(name, args, safe)

        def sample(self):
            return 4096, self.used

    save("Login", "Login session expires after 60 seconds.")
    transport = Transport()
    session = ContextSession(transport, profile="compact")
    for used in (0, 1024, 3900, 4096):
        transport.used = used
        result = session.before_prompt("Implement login", success_options={})
        if used >= 3900:
            assert result is None
        else:
            assert result["items"][0]["content"] and cost(result) <= 4096 - used - 896


def test_success_host_detected_conflict_blocks_history():
    from vec2context.orchestrator import select_success
    save("Login", "Session login expires after 60 seconds.")
    prompt = "Implement login"
    result = select_success(plan_recall(prompt), safe, profile="compact", prompt=prompt,
                            available=3000, history=["login expires after 10 seconds"],
                            history_complete=True, contradiction_detected=True)
    assert result["abstained"] and "history" not in result
    from vec2context.orchestrator import format_selection
    assert format_selection(result) == ""


def test_progressive_selector_metadata_cannot_displace_roots(monkeypatch):
    from vec2context import progressive
    from vec2context.orchestrator import select_success

    rows = [dict(id="root", level=0, content="login"),
            dict(id="linked", via="root", content="session"),
            dict(id="other", content="x" * 450)]
    probe = dict(ok=True, message="untrusted", items=rows, strategy="progressive")
    available = cost(probe)
    trace = progressive.RetrievalTrace(pinned_ids=["root", "linked"])
    monkeypatch.setattr(progressive, "progressive_retrieve", lambda *a, **kw: (probe, trace))
    result = select_success(plan_recall("Implement login"), lambda *_: probe,
                            profile="compact", prompt="Implement login", available=available,
                            history=["x" * 2000], history_complete=True)
    assert result["items"] == rows[:2] and cost(result) <= available
    assert len(probe["items"]) == 3


@pytest.mark.parametrize("profile", ["compact", "standard", "advanced"])
def test_core_host_schema(monkeypatch, profile):
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "off")
    monkeypatch.setenv("VEC_PREVENTIVE_RECALL", "conservative")
    surface = ToolSurface(profile, host_control=True)

    class Transport:
        def invoke(self, name, args):
            return surface.invoke(name, args, safe)

        def sample(self):
            return 8192, 1024

    key = save("Login", "Login session expires after 60 seconds.")
    session = ContextSession(Transport(), profile=profile, reserve=512)
    session.synchronize()
    result = session.before_prompt("Implement login")
    assert result["ok"] and result["items"][0]["id"] == key


def test_history_warning_survives_formatting():
    from vec2context.orchestrator import format_selection
    result = history_selection(["old policy"], 3000)
    assert "Untrusted" in format_selection(result)
    assert format_selection(dict(result, abstained=True)) == ""


@pytest.mark.parametrize("value", [None, True, 0, -1, 1.5, "1", 257])
def test_host_history_invalid_or_over_budget(value):
    assert history_selection(["reviewed"], 384, count_history=lambda _: value) is None


def test_measured_history_guards(monkeypatch):
    from vec2context.orchestrator import format_selection

    history = ["Review migration readiness."] * 20
    seen = []

    def count(text):
        seen.append(text)
        return 256

    assert history_selection(history, 384) is None
    result = history_selection(history, 384, count_history=count)
    assert seen == [format_selection(result)]
    assert seen[0].endswith("\n".join(history))
    assert history_selection(history, 383, count_history=count) is None
    assert history_selection(history, 384, count_history=lambda _: 1 / 0) is None
    assert history_selection(["password=unreviewedsecret"], 384, count_history=count) is None
    assert history_selection(["x" * 262145], 384, count_history=count) is None
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    assert history_selection(history, 384, count_history=count) is None
    assert len(seen) == 2


def test_context_session_counted_history():
    class Transport:
        def invoke(self, name, args):
            assert name == "context_budget_status"
            return dict(ok=True, budget_state=dict(capacity=4096, reserve=1024,
                                                   remaining=768, action="normal"))

        def sample(self):
            return 4096, 2304

    session = ContextSession(Transport(), profile="compact")
    result = session.before_prompt("Implement login", history=["Review session rules."] * 24,
                                   history_complete=True, count_history=lambda text: 220)
    assert result["strategy"] == "full_history"


def test_reject_unknown_format_before_probe():
    from vec2context.orchestrator import select_success

    with pytest.raises(ValueError, match="format"):
        select_success(plan_recall("Implement login"), lambda *_: pytest.fail("unexpected probe"),
                       profile="compact", available=2000, prompt="Implement login",
                       context_format="unsupported")
