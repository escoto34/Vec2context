import pytest

from vec2context import call
from vec2context.consolidation import build_review_queue, is_failure_memory
from vec2context.store import Vault

BASE = dict(
    source="session-1",
    evidence=["log"],
    validation="inference",
    level=3,
)


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "consolidation-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)


def store(**kwargs):
    res = call("memory_store", dict(BASE, **kwargs), True)
    assert res["ok"], res
    return res["items"][0]["id"]


def test_repeated_inferences_never_auto_verify():
    a = store(title="Cache hypothesis A", content="Redis cache evicts auth keys after reboot cycles.", source="agent-1")
    b = store(title="Cache hypothesis B", content="Redis cache evicts auth keys after reboot cycles and deploys.", source="agent-2")
    c = store(title="Cache hypothesis C", content="Redis cache evicts auth keys after reboot cycles and restarts.", source="agent-3")
    with Vault().open(index=False) as v:
        queue = build_review_queue(v.docs.values())
    clusters = [p for p in queue if p.kind == "episodic_cluster"]
    assert len(clusters) == 1
    assert set(clusters[0].ids) == {a, b, c}
    assert clusters[0].independent_sources == 3
    assert clusters[0].promotable is False
    assert clusters[0].recommended_validation == "inference"


def test_verified_independent_sources_marked_promotable_but_shared_hash_collapses():
    a = store(title="Deploy note A", content="Production deploy runs smoke checks before switching traffic.",
              source="docs/a.md", validation="verified", level=2)
    b = store(title="Deploy note B", content="Production deploy runs smoke checks before switching traffic safely.",
              source="docs/b.md", validation="verified", level=2)
    with Vault().open(index=False) as v:
        independent = build_review_queue(v.docs.values())
        shared = build_review_queue(v.docs.values(), anchor_digests={a: "samehash", b: "samehash"})
    ind_item = next(p for p in independent if p.kind == "redundant")
    sh_item = next(p for p in shared if p.kind == "redundant")
    assert ind_item.independent_sources == 2 and ind_item.promotable is True
    assert sh_item.independent_sources == 1 and sh_item.promotable is False


def test_failure_memories_stay_separate_from_positive_facts():
    store(title="Migration rollback failure", content="Direct schema drop failed during production migration rollback.",
          tags=["failure"], scope="outcome=failed")
    store(title="Migration rollback note", content="Direct schema drop failed during production migration rollback test.",
          tags=["postmortem"], scope="outcome=failed", source="session-2")
    pos = store(title="Migration safe procedure", content="Expand and contract schema works during production migration rollback.",
                tags=["migration"], validation="verified", level=2, source="docs/mig.md")
    with Vault().open(index=False) as v:
        assert is_failure_memory(v.docs[pos]) is False
        queue = build_review_queue(v.docs.values())
    assert any(p.kind == "failure_pattern" for p in queue)
    for p in queue:
        if p.kind == "failure_pattern":
            assert pos not in p.ids


def test_scope_exceptions_reported_as_compatible_not_contradiction():
    store(title="API timeout", content="API timeout is 30 seconds globally.",
          level=0, validation="verified", source="docs/a.md")
    store(title="API timeout", content="API timeout is 5 seconds in dev.",
          level=0, validation="verified", source="docs/b.md", scope="env=dev")
    with Vault().open(index=False) as v:
        queue = build_review_queue(v.docs.values())
    assert any(p.kind == "scope_exception" for p in queue)
    assert not any(p.kind == "contradiction" for p in queue)


def test_review_queue_cli(capsys, monkeypatch):
    import json
    import sys
    from vec2context import main

    store(title="API timeout", content="API timeout is 30 seconds globally.",
          level=0, validation="verified", source="docs/a.md")
    store(title="API timeout", content="API timeout is 5 seconds in dev.",
          level=0, validation="verified", source="docs/b.md", scope="env=dev")
    monkeypatch.setattr(sys, "argv", ["vec2context", "review-queue"])
    main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["count"] >= 1
    assert any(item["kind"] == "scope_exception" for item in payload["items"])
