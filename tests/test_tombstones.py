import pytest

from vec2context import call
from vec2context.store import Vault

NOTE = dict(
    title="Delete tombstone test",
    content="Record explicit deletion markers in tombstones log.",
    source="docs/mem.md",
    evidence=["test"],
    validation="verified",
)


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "tombstone-test")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)


def test_delete_records_tombstone_and_import_warns():
    key = call("memory_store", NOTE, True)["items"][0]["id"]
    backup = call("memory_export", {}, True)["items"][0]["backup"]
    assert call("memory_delete", dict(id=key), True)["ok"]
    with Vault().open(index=False) as v:
        assert key in v.tombstones()
    restored = call("memory_import", dict(backup=backup), True)
    assert restored["ok"]
    assert "eliminados previamente" in restored["message"]


def test_checkpoint_cannot_reappear_by_retry_or_external_copy():
    from vec2context import safe

    args = dict(NOTE, operation="1" * 32)
    key = call("context_checkpoint", args)["items"][0]["id"]
    path = Vault().root / (key + ".md")
    stale = path.read_bytes()
    call("memory_delete", {"id": key}, True)
    assert not safe("context_checkpoint", args)["ok"]
    path.write_bytes(stale)
    assert not safe("context_resume", {"id": key})["ok"]
    assert not safe("memory_get", {"id": key})["ok"]
    assert not call("memory_search", {"query": "tombstone"})["items"]
    assert not call("memory_reindex", {})["items"][0]["count"]
    assert call("context_checkpoint", dict(args, operation="2" * 32))["ok"]


def test_delete_and_restore_replay(tmp_path, monkeypatch):
    from vec2context import journal
    from pathlib import Path

    key = call("memory_store", NOTE)["items"][0]["id"]
    backup = call("memory_export", {}, True)["items"][0]["backup"]
    marker = Vault().root / (key + ".deleted")
    with monkeypatch.context() as patch:
        patch.setattr(journal, "atomic", lambda *_: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(OSError):
            call("memory_delete", dict(id=key), True)
    with Vault().open() as v:
        assert key not in v.docs and marker.read_bytes() == b""
    unlink = Path.unlink

    def fail(path, *args, **kwargs):
        if path == marker:
            raise OSError("disk")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail)
        with pytest.raises(OSError):
            call("memory_import", dict(backup=backup), True)
    assert call("memory_get", dict(id=key))["ok"]
    assert not marker.exists()
