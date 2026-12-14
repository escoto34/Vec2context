import os

import pytest

from vec2context import call, store
from vec2context.store import Vault


@pytest.fixture
def watched(tmp_path, monkeypatch):
    pytest.importorskip("inotify_simple")
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_FS_EVENTS", "1")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    key = call("memory_store", dict(title="Fixture", content="Test incremental alphamarker",
                                    evidence=["synthetic"], source="test"))["items"][0]["id"]
    with Vault().open() as v:
        assert v._cache.watch
    return v.root / (key + ".md")


def test_incremental_no_scan(watched, monkeypatch):
    def unexpected(*args):
        raise AssertionError("full scan")

    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", unexpected)
        watched.write_text(watched.read_text().replace("alphamarker", "betamarker"))
        with Vault().open() as v:
            assert v.index.search("betamarker", mode="B")
            assert not v.index.search("alphamarker", mode="B")
        watched.unlink()
        with Vault().open() as v:
            assert not v.docs and not v.index.search("betamarker", mode="B")


@pytest.mark.parametrize("reason", ["timeout", "overflow", "fork"])
def test_lost_events_force_scan(watched, reason, monkeypatch):
    watch = store._snapshot[1].watch
    watched.unlink()
    watch.queue.read(timeout=0)
    if reason == "timeout":
        watch.until = 0
    elif reason == "fork":
        watch.pid = -1
    else:
        from inotify_simple import Event, flags
        monkeypatch.setattr(watch.queue, "read", lambda **kw: [Event(-1, flags.Q_OVERFLOW, 0, "")])
    with Vault().open() as v:
        assert not v.docs and not v.index.search("alphamarker", mode="B")
        assert v._cache.watch is not watch


def test_index_free_change(watched):
    watched.unlink()
    with Vault().open(index=False) as v:
        assert not v.docs
    with Vault().open() as v:
        assert not v.index.search("alphamarker", mode="B")


def test_no_usage_writes(watched, monkeypatch):
    monkeypatch.setenv("VEC_TRACK_USAGE", "0")
    original = watched.stat()
    assert call("memory_get", {"id": watched.stem})["ok"]
    assert watched.stat().st_ino == original.st_ino
