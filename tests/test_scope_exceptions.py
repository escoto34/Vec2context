import pytest

from vec2context import call, safe
from vec2context.evidence_policy import Review
from vec2context.scope import is_exception, normalize_scope, parse_scope, scopes_conflict, scopes_overlap, specificity
from vec2context.store import Vault

NOTE = dict(
    title="API timeout",
    content="API timeout is 30 seconds for standard requests.",
    source="docs/api.md",
    evidence=["policy"],
    validation="verified",
)


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "scope-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    monkeypatch.delenv("VEC_EVIDENCE_POLICY", raising=False)


def save(**kwargs):
    res = call("memory_store", dict(NOTE, **kwargs), True)
    assert res["ok"], res
    return res["items"][0]["id"]


def test_normalize_and_helpers():
    assert normalize_scope("component=front; env=produccion") == "component=frontend,env=prod"
    assert parse_scope("env=desarrollo, version=2.x") == {"env": "dev", "version": "2.x"}
    assert specificity(None) == 0
    assert specificity("env=prod,component=api") == 2
    assert is_exception(None, "env=dev")
    assert is_exception("env=prod", "env=prod,component=api")
    assert not is_exception("env=prod", "env=dev")
    assert scopes_overlap(None, "env=dev")
    assert not scopes_overlap("env=prod", "env=dev")
    assert not scopes_conflict(None, "env=dev")
    assert not scopes_conflict("env=prod", "env=dev")
    assert scopes_conflict("env=prod,component=api", "component=api,env=production")


@pytest.mark.parametrize("bad", [
    "",
    "   ",
    "prod",
    "project=other",
    "user=0",
    "uid=1000",
    "owner=admin",
    "vault=shared",
    "home=/tmp",
    "env=prod,env=dev",
    "env=",
    "BAD KEY=1",
    ",".join(f"k{i}=v{i}" for i in range(9)),
])
def test_invalid_or_reserved_scopes_rejected(bad):
    assert not safe("memory_store", dict(NOTE, scope=bad))["ok"]


def test_general_rule_and_specific_exception_coexist():
    general = save(level=0, content="API timeout is 30 seconds globally.")
    exception = save(level=0, scope="env=dev", content="API timeout is 5 seconds in dev.")
    assert general != exception
    assert not call("memory_conflicts", {})["items"]
    rows = call("context_retrieve", dict(query=""))["items"]
    assert {r["id"] for r in rows} == {general, exception}


def test_prod_vs_dev_and_frontend_vs_backend_no_false_conflict():
    prod = save(scope="env=produccion", content="API timeout is 30 seconds in production.")
    dev = save(scope="env=development", content="API timeout is 5 seconds in development.")
    fe = save(scope="component=front", content="API timeout is 10 seconds in frontend.")
    be = save(scope="component=backend", content="API timeout is 60 seconds in backend.")
    v1 = save(scope="version=1.x", content="API timeout is 15 seconds for v1.")
    v2 = save(scope="version=2.x", content="API timeout is 45 seconds for v2.")
    assert len({prod, dev, fe, be, v1, v2}) == 6
    assert not call("memory_conflicts", {})["items"]
    with Vault().open(index=False) as v:
        review = Review(v, [v.docs[k] for k in (prod, dev, fe, be, v1, v2)])
        for k in (prod, dev, fe, be, v1, v2):
            assert review.state(v.docs[k]) != "disputed"


def test_same_scope_contradiction_still_detected():
    save(scope="env=prod", content="API timeout is 30 seconds.")
    conflict = call("memory_store", dict(NOTE, scope="env=production", content="API timeout is 90 seconds."), True)
    assert not conflict["ok"]
    assert "Conflicto" in conflict["message"]


def test_same_scope_disputed_via_different_title():
    first = save(title="Backend timeout", scope="component=backend,env=prod",
                 content="Backend timeout is 30 seconds.")
    second = save(title="Backend placeholder", scope="env=production,component=backend",
                  content="Temporary backend placeholder note for review.")
    assert call("memory_update", dict(
        NOTE, id=second, version=1, title="Backend espera policy",
        scope="env=production,component=backend",
        content="Backend timeout is 120 seconds.",
    ), True)["ok"]
    with Vault().open(index=False) as v:
        review = Review(v, [v.docs[first], v.docs[second]])
        assert review.state(v.docs[first]) == "disputed"
        assert review.state(v.docs[second]) == "disputed"


def test_scope_with_validity_intervals():
    start = "2030-01-01T00:00:00+00:00"
    end = "2030-02-01T00:00:00+00:00"
    save(scope="env=prod", content="API timeout is 30 seconds.")
    exc = save(scope="env=prod,feature=migration", valid_from=start, valid_until=end,
               content="API timeout is 120 seconds during migration.")
    ev = call("memory_evidence", dict(id=exc))["items"][0]
    assert ev["scope"] == "env=prod,feature=migration"
    assert ev["valid_from"] == start and ev["valid_until"] == end


def test_update_preserves_and_clears_scope_with_grant():
    key = save(scope="env=staging")
    edit = dict(NOTE, id=key, version=1)
    assert call("memory_update", edit, grant=True)["ok"]
    assert not safe("memory_update", dict(edit, scope=None))["ok"]
    assert call("memory_update", edit)["ok"]
    assert call("memory_evidence", dict(id=key))["items"][0]["scope"] == "env=staging"
    assert call("memory_update", dict(edit, version=2, scope=None), True)["ok"]
    assert "scope" not in call("memory_evidence", dict(id=key))["items"][0]
    assert call("memory_evidence", dict(id=key, version=1))["items"][0]["scope"] == "env=staging"


def test_legacy_markdown_omits_scope_and_export_roundtrip():
    legacy = save(title="Legacy rule", content="Always run unit tests before commit.")
    assert b'"scope"' not in (Vault().root / (legacy + ".md")).read_bytes()
    scoped = save(scope="component=cli", content="CLI uses exit code 2 on misuse.")
    backup = call("memory_export", {}, True)["items"][0]["backup"]
    call("memory_delete", dict(id=scoped), True)
    call("memory_delete", dict(id=legacy), True)
    assert call("memory_import", dict(backup=backup), True)["ok"]
    assert call("memory_evidence", dict(id=scoped))["items"][0]["scope"] == "component=cli"
    assert "scope" not in call("memory_evidence", dict(id=legacy))["items"][0]


def test_scope_does_not_cross_project_isolation(monkeypatch):
    monkeypatch.setenv("VEC_PROJECT", "proj-a")
    key_a = save(scope="env=prod", content="API timeout is 30 seconds in project A.")
    monkeypatch.setenv("VEC_PROJECT", "proj-b")
    assert not safe("memory_get", dict(id=key_a))["ok"]
    assert not call("memory_search", dict(query="timeout"))["items"]
