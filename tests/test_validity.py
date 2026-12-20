import pytest

from vec2context import call, safe, store
from vec2context.store import Vault

START = "2030-01-01T00:00:00+00:00"
END = "2030-01-02T00:00:00+00:00"
BEFORE = "2029-12-31T23:59:59+00:00"
NOTE = dict(title="Retention", content="Keep bluearchive for 15 days.", source="test",
            evidence=["policy"], validation="verified")


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "validity-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    now = [BEFORE]
    monkeypatch.setattr(store, "validity_clock", lambda: now[0], raising=False)
    return now


def save(**kwargs):
    return call("memory_store", dict(NOTE, **kwargs), True)["items"][0]["id"]


def test_cross_boundaries_without_writes(clock, monkeypatch):
    monkeypatch.setenv("VEC_FS_EVENTS", "1")
    monkeypatch.setenv("VEC_INDEX_MANIFEST", "1")
    key = save(valid_from="2029-12-31T18:00:00-06:00", valid_until=END)
    path = Vault().root / (key + ".md")
    original = path.read_bytes()
    for now, visible in [(BEFORE, False), (START, True), (END, False), (START, True)]:
        clock[0] = now
        for tool in ("memory_search", "context_retrieve"):
            rows = call(tool, dict(query="bluearchive"))["items"]
            assert (key in {r["id"] for r in rows}) == visible
        assert path.read_bytes() == original
    clock[0] = END
    assert not safe("memory_get", dict(id=key))["ok"]
    assert call("memory_reindex", {})["ok"]
    assert not call("memory_search", dict(query="bluearchive"))["items"]
    row = call("memory_evidence", dict(id=key))["items"][0]
    assert row["valid_from"] == START and row["valid_until"] == END


def test_adjacent_rules(clock):
    first = save(level=0, valid_until=START)
    second = save(level=0, valid_from=START, content="Keep bluearchive for 30 days.")
    for instant, key in [(BEFORE, first), (START, second)]:
        clock[0] = instant
        assert [r["id"] for r in call("context_retrieve", dict(query=""))["items"]] == [key]
        assert not call("memory_conflicts", {})["items"]


def test_revision_preserves_and_clears_bounds(clock):
    key = save()
    change = dict(NOTE, id=key, version=1, valid_until=END)
    assert call("memory_update", change, True)["ok"]
    assert "valid_until" not in call("memory_evidence", dict(id=key, version=1))["items"][0]
    edit = dict(NOTE, id=key, version=2)
    assert call("memory_update", edit, grant=True)["ok"]
    assert not safe("memory_update", dict(edit, valid_until=None))["ok"]
    assert call("memory_update", edit)["ok"]
    clock[0] = END
    assert not safe("memory_get", dict(id=key))["ok"]
    assert call("memory_update", dict(edit, version=3, valid_until=None), True)["ok"]
    assert call("memory_get", dict(id=key))["ok"]


@pytest.mark.parametrize("start,end", [(END, START), (END, END), ("2030-01-01", END),
                                        ("2030-01-01T00:00:00", END), (START, "bad")])
def test_invalid_interval(start, end):
    assert not safe("memory_store", dict(NOTE, valid_from=start, valid_until=end))["ok"]


def test_expiration_across_paths(clock, monkeypatch):
    target = save(valid_until=START, tags=["release"])
    save(title="Build", content="Compile the release before deployment", relations=[target],
         source="build", tags=["release"])
    checkpoint = call("context_checkpoint", dict(NOTE, operation="a" * 32, valid_until=START))
    resume = dict(id=checkpoint["items"][0]["id"])
    assert call("context_resume", resume)["ok"]
    assert call("skill_discover", {})["items"]
    query = dict(query="deployment", budget=3000, depth=1)
    assert target in {r["id"] for r in call("context_retrieve", query)["items"]}
    clock[0] = START
    assert not safe("context_resume", resume)["ok"]
    assert not call("skill_discover", {})["items"]
    assert target not in {r["id"] for r in call("context_retrieve", query)["items"]}
    monkeypatch.setenv("VEC_ADAPTIVE_CONTEXT", "auto")
    rows = call("context_retrieve", dict(query="deployment", budget=3000))["items"]
    assert [row["title"] for row in rows] == ["Build"]


def test_disjoint_intervals_and_duplicate_guards(clock):
    save(valid_until=START)
    assert not safe("memory_store", dict(NOTE, valid_from=BEFORE))["ok"]
    save(valid_from=START)
    assert not safe("memory_store", dict(NOTE, valid_from=END))["ok"]


def test_transaction_clock_and_legacy_format(clock):
    key = save(valid_from=START)
    with Vault().open(index=False) as v:
        clock[0] = START
        assert not store.in_force(v.docs[key])
    with Vault().open(index=False) as v:
        assert store.in_force(v.docs[key])
    legacy = save(title="Legacy", content="Check replicas before migration")
    assert b"valid_" not in (Vault().root / (legacy + ".md")).read_bytes()


def test_warm_events_recheck_only_changed_intervals(clock, monkeypatch):
    pytest.importorskip("inotify_simple")
    monkeypatch.setenv("VEC_FS_EVENTS", "1")
    save(valid_from=START)
    with Vault().open() as v:
        assert v._cache.watch
    sync = Vault.sync
    updates = []

    def tracked(self, keys=None, **kwargs):
        updates.append(keys)
        return sync(self, keys, **kwargs)

    monkeypatch.setattr(Vault, "sync", tracked)
    for now in (BEFORE, START, START, END):
        clock[0] = now
        call("memory_stats", {})
    assert len(updates) == 1 and len(updates[0]) == 1


def test_mcp_restore_and_history(clock):
    from vec2context.profiles import ToolSurface

    tools = ToolSurface("standard")
    key = tools.invoke("memory_store", dict(NOTE, valid_from=START, valid_until=END), safe)["items"][0]["id"]
    backup = call("memory_export", {}, True)["items"][0]["backup"]
    call("memory_delete", dict(id=key), True)
    assert call("memory_import", dict(backup=backup), True)["ok"]
    assert not tools.invoke("memory_get", dict(id=key), safe)["ok"]
    clock[0] = START
    assert tools.invoke("memory_get", dict(id=key), safe)["ok"]
    clock[0] = END
    assert not tools.invoke("memory_get", dict(id=key), safe)["ok"]
    record = tools.invoke("memory_evidence", dict(id=key), safe)["items"][0]
    assert (record["valid_from"], record["valid_until"]) == (START, END)


def test_expired_secondary_cannot_be_merged(clock):
    key = save(valid_until=START)
    other = save(title="Release", content="Release audit must succeed.")
    args = dict(primary=dict(NOTE, id=other, version=1), secondary=dict(id=key), secondary_version=1)
    assert call("memory_consolidate", args, grant=True)["ok"]
    clock[0] = START
    assert not safe("memory_consolidate", args)["ok"]
    assert call("memory_get", dict(id=other))["items"][0]["version"] == 1


def test_expiry_wave_crosses_and_rebuilds():
    pytest.importorskip("inotify_simple")
    from benchmarks.expiry_wave import run

    report = run(10)
    assert len(report["arms"]) == 5
    assert report["arms"][-1]["watch"]
