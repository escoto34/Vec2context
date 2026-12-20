import json
import os

import pytest

from vec2context import call, safe, hooks
from vec2context.evidence_policy import bind, Review, source_hash
from vec2context.host_context import ContextSession
from vec2context.policy_config import option
from vec2context.preventive import plan_recall
from vec2context.profiles import ToolSurface
from vec2context.retrieval import tokens
from vec2context.store import Vault, dump


@pytest.fixture(autouse=True)
def scope(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", str(root))
    for name in ("VEC_E5_DIR", "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION",
                 "VEC_CONTEXT_POLICY", "VEC_EVIDENCE_POLICY", "VEC_EVIDENCE_ROOT",
                 "VEC_PREVENTIVE_RECALL", "VEC_MCP_MODEL_WRITES", "VEC_MCP_PROFILE", "VEC_RELATION_DEPTH"):
        monkeypatch.delenv(name, raising=False)
    return root


def draft(**kw):
    return dict(dict(title="API authentication", content="Authentication uses opaque server sessions for this repository.",
                     source="docs/auth.md", evidence=["synthetic review"], validation="verified"), **kw)


def save(**kw):
    result = call("memory_store", draft(**kw))
    assert result["ok"], result
    return result["items"][0]["id"]


def review(key, **kw):
    with Vault().open(index=False) as v:
        note = v.docs[key]
        return Review(v, [note], **kw).state(note)


@pytest.mark.parametrize("prompt, expected", [
    ("Añade un login", "autenticacion"), ("Fix the migration", "database"),
    ("Continúa", ""), ("Hola, gracias", None), ("What is 2+2?", None),
    ("[checkpoint] reviewed state", None), ("password=supersecret please add auth", None),
    ("x" * 4097, None),
])
def test_planner(prompt, expected):
    result = plan_recall(prompt, profile="compact")
    if expected is None:
        assert result is None
    else:
        assert result.budget == 200 and result.limit == 2
        assert result.query == "" if expected == "" else expected in result.query


def test_presets_and_independent_ablation(monkeypatch):
    assert option("VEC_PREVENTIVE_RECALL") == "off"
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "adaptive")
    assert option("VEC_EVIDENCE_POLICY") == "warn"
    monkeypatch.setenv("VEC_PREVENTIVE_RECALL", "off")
    assert option("VEC_PREVENTIVE_RECALL") == "off"
    assert option("VEC_MCP_MODEL_WRITES") == "inference"
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "invalid")
    with pytest.raises(ValueError):
        option("VEC_PREVENTIVE_RECALL")


def test_proactive_hook_only_safe_handles(monkeypatch):
    key = save()
    prompt = dict(hook_event_name="UserPromptSubmit", prompt="Añade un login")
    assert hooks.codex(prompt) is None
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "adaptive")
    result = hooks.claude(prompt)
    assert key in str(result)
    assert "opaque" not in str(result) and "login" not in str(result)
    assert hooks.codex(dict(prompt, prompt="Hola")) is None


def test_source_change_and_strict_read(scope, monkeypatch):
    key = save()
    source = scope / "auth.md"
    source.write_text("Opaque sessions", encoding="utf8")
    with Vault().open(index=False) as v:
        bind(v, key, "auth.md")
    assert review(key) == "source_matches"
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "strict")
    result = call("memory_get", {"id": key, "budget": 320, "offset": 0})
    assert result["items"][0]["review"] == "source_matches"
    source.write_text("Signed credentials", encoding="utf8")
    assert review(key) == "source_changed"
    assert not call("memory_get", {"id": key})["ok"]
    result = call("context_retrieve", {"query": "authentication", "budget": 320})
    assert result["items"][0]["review"] == "source_changed"
    assert "summary" not in result["items"][0]
    assert tokens(dump(result["items"])) <= 320
    # Explicit historical evidence still exists for review.
    assert call("memory_evidence", {"id": key})["items"][0]["content"]
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "warn")
    assert call("memory_get", {"id": key})["items"][0]["review"] == "source_changed"
    source.unlink()
    assert review(key) == "source_missing"


@pytest.mark.parametrize("format, initial, changed, different", [
    ("json", '{"server":{"port":8042},"theme":"dark"}', '{"server":{"port":8042},"theme":"light"}', '{"server":{"port":9091}}'),
    ("toml", '[server]\nport=8042\n[ui]\ntheme="dark"', '[server]\nport=8042\n[ui]\ntheme="light"', '[server]\nport=9091'),
])
def test_value_anchor(format, initial, changed, different, scope):
    key = save(title="Backend port", content="Production backend listens on port 8042.")
    source = scope / ("config." + format)
    source.write_text(initial)
    with Vault().open(index=False) as v:
        with pytest.raises(ValueError):
            bind(v, key, source.name, selector="/server/port", format=format, expected=9000)
        bind(v, key, source.name, selector="/server/port", format=format, expected=8042)
    assert review(key) == "value_matches"
    source.write_text(changed)
    assert review(key) == "value_matches"
    source.write_text(different)
    assert review(key) == "value_changed"


def test_expiry_and_note_manual_edit(scope):
    key = save()
    (scope / "source.md").write_text("auth policy")
    with Vault().open(index=False) as v:
        bind(v, key, "source.md", ttl=10, now=100)
    assert review(key, now=109) == "source_matches"
    assert review(key, now=110) == "expired"
    with Vault().open(index=False) as v:
        old = v.docs[key]
        v.save(old.model_copy(update={"content": "Different manually edited authentication policy."}))
    assert review(key, now=101) == "record_changed"


@pytest.mark.parametrize("name", ["../else", "/etc/passwd", ".env", ".git/config", "a//b", "private.pem"])
def test_invalid_source_paths(scope, name):
    with pytest.raises(ValueError):
        source_hash(scope, name)


def test_symlink_fifo_and_oversize(scope):
    (scope / "link").symlink_to("/etc/passwd")
    with pytest.raises(OSError):
        source_hash(scope, "link")
    os.mkfifo(scope / "fifo")
    with pytest.raises(ValueError):
        source_hash(scope, "fifo")
    (scope / "large").write_bytes(b"a" * (1024 * 1024 + 1))
    with pytest.raises(ValueError):
        source_hash(scope, "large")


def test_ambiguous_json_and_secret_selector(scope):
    key = save()
    (scope / "config.json").write_text('{"port":1,"port":2,"token":"fake"}')
    with Vault().open(index=False) as v:
        for selector in ("/port", "/token"):
            with pytest.raises(ValueError):
                bind(v, key, "config.json", selector=selector, expected=2)


def test_conflict_not_denial_by_rejected_write(scope, monkeypatch):
    key = save(title="Backend port", content="Production backend uses port 8042.")
    result = call("memory_store", draft(title="Backend port", content="Production backend uses port 9091."))
    assert not result["ok"]
    assert review(key) == "review_requested"
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "strict")
    assert call("memory_get", {"id": key})["ok"]
    other = save(title="Frontend port", content="Production frontend uses port 5180.")
    assert call("memory_update", draft(id=other, version=1, title="Backend TCP port", content="Production backend uses port 9091."), True)["ok"]
    assert review(key) == "disputed"
    assert not call("memory_get", {"id": key})["ok"]


def test_no_self_promote_in_all_profiles(monkeypatch):
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "adaptive")
    for i, profile in enumerate(("compact", "standard", "advanced")):
        surface = ToolSurface(profile)
        args = draft(title=f"Independent project fact {i}", content=f"Component {i} uses a unique strategy for task {i}.",
                     validation="user" if profile == "compact" else "verified")
        key = surface.invoke("memory_store", args, safe)["items"][0]["id"]
        assert call("memory_get", {"id": key})["items"][0]["validation"] == "inference"
    assert "bind" not in ToolSurface("advanced").tools


def test_history_timestamp_and_version():
    key = save()
    before = call("memory_evidence", {"id": key})["items"][0]
    assert call("memory_update", draft(id=key, version=1, content="Authentication now uses signed browser credentials."), True)["ok"]
    result = call("memory_evidence", {"id": key, "at": before["updated"]})
    assert result["items"][0]["version"] == 1
    assert result["items"][0]["content"] == before["content"]
    for args in ({"at": "2000-01-01T00:00:00Z"}, {"at": "2026-01-01"}, {"at": before["updated"], "version": 1}):
        assert not safe("memory_evidence", dict(id=key, **args))["ok"]


def test_graph_depth_and_cycle():
    leaf = save(title="Terminal constraint", content="Immutable serializer requires stable order.")
    mid = save(title="Bridge decision", content="Repository adapters use canonical ordering.", relations=[leaf])
    root = save(title="Quasar module", content="Quasar module integrates a separate component.", relations=[mid])
    assert call("memory_update", draft(id=leaf, version=1, title="Terminal constraint", content="Immutable serializer requires stable order.", relations=[root]), True)["ok"]
    normal = call("context_retrieve", {"query": "quasar", "limit": 8, "budget": 800})
    deep = call("context_retrieve", {"query": "quasar", "limit": 8, "budget": 800, "depth": 3})
    assert leaf not in {row["id"] for row in normal["items"]}
    ids = [row["id"] for row in deep["items"]]
    assert leaf in ids and len(ids) == len(set(ids))
    assert tokens(dump(deep["items"])) <= 800
    assert next(row for row in deep["items"] if row["id"] == leaf)["via"] == mid


def test_anchor_removal(scope):
    key = save()
    (scope / "source.md").write_text("policy")
    with Vault().open(index=False) as v:
        bind(v, key, "source.md")
    assert call("memory_delete", {"id": key}, True)["ok"]
    assert json.loads((Vault().root / "evidence-policy.json").read_text()) == {}


def test_host_lifecycle(monkeypatch):
    class Transport:
        def __init__(self):
            self.used = 3000
            self.requests = 0
        def invoke(self, name, args):
            return call(name, args)
        def sample(self):
            return 10000, self.used
        def request_compaction(self):
            self.requests += 1
    save()
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "adaptive")
    transport = Transport()
    host = ContextSession(transport, profile="compact")
    assert host.before_prompt("Añade un login") is None
    assert host.synchronize()["ok"]
    assert host.before_prompt("Añade un login")["items"]
    plan = host.prepare_compaction(draft(title="Checkpoint work", content="Complete the authentication tests next.", level=1))
    assert transport.requests == 1 and plan.state == "requested"
    transport.used = 500
    result = host.compaction_finished(succeeded=True, fresh_sample=True)
    assert result["ok"] and plan.state == "restored"


def test_lab_graph_override(monkeypatch):
    from vec2context.policy_config import relation_depth
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "lab")
    assert relation_depth() == 2
    monkeypatch.setenv("VEC_RELATION_DEPTH", "0")
    assert relation_depth() == 0
    monkeypatch.setenv("VEC_RELATION_DEPTH", "4")
    with pytest.raises(ValueError):
        relation_depth()


def test_strict_graph_cannot_walk_hidden_parent(scope, monkeypatch):
    leaf = save(title="Leaf constraint", content="Serializer requires canonical representation.")
    mid = save(title="Mid decision", content="Adapters use a separate resource.", relations=[leaf])
    root = save(title="Zebraword", content="Zebraword module interacts with a bridge.", relations=[mid])
    path = scope / "mid.txt"
    path.write_text("reviewed source")
    with Vault().open(index=False) as v:
        bind(v, mid, "mid.txt")
    path.write_text("new source")
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    rows = call("context_retrieve", {"query": "zebraword", "depth": 3})["items"]
    assert root in {x["id"] for x in rows}
    assert leaf not in {x["id"] for x in rows}


def test_small_budget_no_stale_summary(scope, monkeypatch):
    key = save()
    path = scope / "auth.md"
    path.write_text("old")
    with Vault().open(index=False) as v:
        bind(v, key, "auth.md")
    path.write_text("new")
    monkeypatch.setenv("VEC_CONTEXT_POLICY", "strict")
    for budget in (1, 64, 100, 320):
        result = call("context_retrieve", {"query": "auth", "budget": budget})
        assert tokens(dump(result["items"])) <= budget
        assert all("summary" not in x for x in result["items"] if x["id"] == key)


def test_no_relation_slots_lost():
    for i in range(4):
        save(title=f"Zebra component {i}", content=f"Zebra component {i} has a separate integration routine.")
    base = call("context_retrieve", {"query": "zebra", "limit": 4, "budget": 800})
    deep = call("context_retrieve", {"query": "zebra", "limit": 4, "budget": 800, "depth": 3})
    assert len(base["items"]) > 1
    assert deep["items"] == base["items"]


def test_corrupt_anchor_does_not_block_delete():
    key = save()
    (Vault().root / "evidence-policy.json").write_text("not json")
    result = call("memory_delete", {"id": key}, True)
    assert result["ok"] and "no retirada" in result["message"]
    with Vault().open(index=False) as vault:
        assert key not in vault.docs


@pytest.mark.parametrize("algorithm", ["sha1", "sha256"])
def test_operator_commit_evidence(scope, algorithm):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=scope, text=True).strip()

    git("init", "-q", "--object-format=" + algorithm)
    path = scope / "check.py"
    path.write_text("assert 2 + 2 == 4\n")
    git("add", "check.py")
    git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    commit = git("rev-parse", "HEAD")
    key = save(validation="inference")
    with Vault().open(index=False) as v:
        note = v.docs[key]
        for ref in ("HEAD", commit[:12], "0"*len(commit), commit + ":check.py"):
            with pytest.raises(ValueError):
                bind(v, key, "check.py", commit=ref)
        bind(v, key, "check.py", commit=commit)
        assert Review(v, [note]).state(note) == "source_matches"
        assert note.validation == "inference"
        path.write_text("assert False\n")
        assert Review(v, [note]).state(note) == "source_changed"
        with pytest.raises(ValueError):
            bind(v, key, "check.py", commit=commit)


def test_duplicate_anchor_is_unavailable(scope):
    key = save()
    with Vault().open(index=False) as v:
        manifest = v.root / "evidence-policy.json"
        manifest.write_text('{"x": {}, "x": {}}')
        manifest.chmod(0o600)
        assert Review(v, [v.docs[key]]).state(v.docs[key]) == "policy_unavailable"


def skill_support(root, count=2):
    ids = []
    for i in range(count):
        name = f"check{i}.txt"
        text = f"Inspect replica number {i} before migration."
        (root / name).write_text(text)
        ids.append(save(title=f"Replica {i}", content=text, source=name, level=2, tags=["migration"]))
    return dict(name="inspect-replicas", description="Check all replicas before migration",
                procedure="Review replication lag before proceeding.", ids=ids)


@pytest.mark.parametrize("case", ["unbound", "shared", "copy", "selectors", "expired"])
def test_strict_skill_support(scope, monkeypatch, case):
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    draft = skill_support(scope)
    first, second = draft["ids"]
    with Vault().open(index=False) as v:
        if case == "selectors":
            (scope / "data.json").write_text('{"a":1,"b":2}')
            for key, field, value in [(first, "a", 1), (second, "b", 2)]:
                bind(v, key, "data.json", selector="/" + field, expected=value)
        else:
            bind(v, first, "check0.txt")
            if case == "copy":
                (scope / "check1.txt").write_bytes((scope / "check0.txt").read_bytes())
            if case != "unbound":
                bind(v, second, "check0.txt" if case == "shared" else "check1.txt",
                     **({"now": 1} if case == "expired" else {}))
    assert not call("skill_discover", {})["items"]
    assert not safe("skill_generate", draft)["ok"]


def test_strict_skill_rechecks_every_dependency(scope, monkeypatch):
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    draft = skill_support(scope, 3)
    with Vault().open(index=False) as v:
        for i, key in enumerate(draft["ids"]):
            bind(v, key, f"check{i}.txt")
    ref = dict(id=call("skill_generate", draft)["items"][0]["id"])
    assert call("skill_validate", ref)["ok"]
    (scope / "check2.txt").unlink()
    assert len(call("skill_discover", {})["items"][0]["relations"]) == 2
    assert not safe("skill_validate", ref)["ok"]
    assert not safe("skill_approve", ref, True)["ok"]


def test_strict_skill_after_publication(scope, monkeypatch):
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    draft = skill_support(scope)
    with Vault().open(index=False) as v:
        for i, key in enumerate(draft["ids"]):
            bind(v, key, f"check{i}.txt")
    ref = dict(id=call("skill_generate", draft)["items"][0]["id"])
    assert call("skill_approve", ref, True)["ok"]
    assert call("memory_get", ref)["ok"]
    (scope / "check0.txt").write_text("Retired")
    assert review(ref["id"]) == "support_changed"
    assert not call("memory_get", ref)["ok"]
    assert call("memory_evidence", ref)["ok"]


def test_strict_skill_keeps_less_used_source(scope, monkeypatch):
    monkeypatch.setenv("VEC_EVIDENCE_POLICY", "strict")
    draft = skill_support(scope, 9)
    with Vault().open(index=False) as v:
        for key in draft["ids"][:-1]:
            bind(v, key, "check0.txt")
        bind(v, draft["ids"][-1], "check8.txt")
    for key in draft["ids"][:-1]:
        assert call("memory_get", dict(id=key))["ok"]
    ids = call("skill_discover", {})["items"][0]["relations"]
    assert len(ids) == 8 and draft["ids"][-1] in ids
    assert call("skill_generate", dict(draft, ids=ids))["ok"]
