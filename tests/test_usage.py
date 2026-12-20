"""Opt-in access metadata must not mutate stored knowledge."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from vec2context import call, safe
from vec2context.store import Vault


@pytest.fixture
def note(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "usage-test")
    monkeypatch.setenv("VEC_TRACK_USAGE", "sidecar")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    draft = dict(title="Deployment", content="Deployment requires two independent reviewers.",
                 source="local-test", evidence=["synthetic"])
    key = call("memory_store", draft)["items"][0]["id"]
    return key, Vault().root / (key + ".md"), draft


@pytest.mark.parametrize("cache,events", [("0","0"), ("1","0"), ("1","1")])
def test_counts_survive_reopen_export_and_update(note, monkeypatch, cache, events):
    key, path, draft = note
    monkeypatch.setenv("VEC_RECORD_CACHE", cache)
    monkeypatch.setenv("VEC_FS_EVENTS", events)
    before = path.read_bytes()
    for _ in range(3):
        assert call("memory_get", dict(id=key))["items"][0]["content"] == draft["content"]
    assert path.read_bytes() == before
    counter = path.with_suffix(".usage")
    assert counter.stat().st_mode & 0o777 == 0o600
    assert draft["content"] not in counter.read_text()
    call("memory_reindex", {})
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 3 and vault.docs[key].accessed
    backup = call("memory_export", {}, True)["items"][0]["backup"]
    assert json.loads((path.parent / (backup + ".json")).read_text())[0]["uses"] == 3
    call("memory_update", dict(draft, id=key, version=1), True)
    assert json.loads(path.read_text().splitlines()[1])["uses"] == 3
    call("memory_get", dict(id=key))
    monkeypatch.setenv("VEC_TRACK_USAGE", "1")
    call("memory_get", dict(id=key))
    assert json.loads(path.read_text().splitlines()[1])["uses"] == 5
    call("memory_delete", dict(id=key), True)
    assert not counter.exists()


def test_sidecar_failure_and_read_only(note, monkeypatch):
    key, path, _ = note
    assert not call("memory_get", dict(id=key, budget=1))["ok"]
    assert not path.with_suffix(".usage").exists()
    call("memory_get", dict(id=key, offset=0))
    counter = path.with_suffix(".usage")
    before = counter.read_bytes()
    monkeypatch.setenv("VEC_MCP_READ_ONLY", "1")
    assert call("memory_get", dict(id=key))["ok"]
    assert counter.read_bytes() == before
    counter.write_bytes(b"broken")
    assert not safe("memory_get", dict(id=key))["ok"]
    counter.unlink()
    counter.symlink_to(path)
    assert not safe("memory_get", dict(id=key))["ok"]


def test_counter_cannot_override_replaced_markdown(note):
    key, path, _ = note
    original = path.read_bytes()
    call("memory_get", dict(id=key))
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(original)
    temporary.replace(path)
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 0


def test_parallel_reads_and_disabled_tracking(note, monkeypatch):
    key, path, _ = note
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(lambda _: call("memory_get", dict(id=key)), range(12)))
    assert all(r["ok"] for r in results)
    monkeypatch.setenv("VEC_TRACK_USAGE", "0")
    call("memory_get", dict(id=key))
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 12
    assert json.loads(path.read_text().splitlines()[1])["uses"] == 0


def test_counter_interruption_preserves_previous_count(note, monkeypatch):
    from vec2context import store
    key, path, _ = note
    call("memory_get", dict(id=key))
    previous = path.with_suffix(".usage").read_bytes()
    def fail(src, dest):
        assert dest == path.with_suffix(".usage")
        raise OSError("synthetic write failure")
    monkeypatch.setattr(store.os, "replace", fail)
    with pytest.raises(OSError):
        call("memory_get", dict(id=key))
    assert path.with_suffix(".usage").read_bytes() == previous
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 1


def test_process_lock_and_abrupt_exit(note):
    import subprocess
    import sys

    key, path, _ = note
    script = """
import os,sys
from vec2context import call
for _ in range(4):
    assert call("memory_get", {"id": sys.argv[1]})["ok"]
os._exit(0)
"""
    workers = [subprocess.Popen([sys.executable, "-c", script, key]) for _ in range(3)]
    assert [worker.wait(timeout=30) for worker in workers] == [0]*3
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 12
    assert json.loads(path.read_text().splitlines()[1])["uses"] == 0


def test_events_refresh_metadata_without_markdown_scan(note, monkeypatch):
    pytest.importorskip("inotify_simple")
    key, path, _ = note
    monkeypatch.setenv("VEC_FS_EVENTS", "1")
    call("memory_get", dict(id=key))
    with Vault().open(index=False) as vault:
        assert vault._cache.watch
    def fail(*args):
        pytest.fail("unexpected full scan")
    monkeypatch.setattr(Vault, "_load_notes", fail)
    call("memory_get", dict(id=key))
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 2
    path.with_suffix(".usage").unlink()
    with Vault().open(index=False) as vault:
        assert vault.docs[key].uses == 0


def test_usage_informs_skills_without_changing_retrieval(note):
    from vec2context.store import Record
    key, _, _ = note
    with Vault().open(index=False) as vault:
        for i in range(2):
            vault.save(Record(id=f"{i:032x}", title=f"Database {i}",
                              content=f"Database schema {i} requires integration tests.",
                              level=2, validation="verified", tags=["migration"],
                              source=f"fixture{i}", evidence=["test"], project=vault.project,
                              user=vault.user, version=1, updated="2026", created="2026"))
    before = call("context_retrieve", dict(query="database schema"))
    first, second = call("skill_discover", {})["items"][0]["relations"]
    assert key not in (first, second)
    call("memory_get", dict(id=second))
    assert call("skill_discover", {})["items"][0]["relations"] == [second, first]
    assert call("context_retrieve", dict(query="database schema")) == before
