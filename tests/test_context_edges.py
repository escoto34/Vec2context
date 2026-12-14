import sqlite3

import pytest

from vec2context import call
from vec2context.retrieval import Index, tokens
from vec2context.store import dump


@pytest.fixture(autouse=True)
def scope(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "edges")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)


def critical():
    return call("memory_store", dict(title="A" * 180,
                content="SQLite database policy " + "long note words " * 290,
                source="synthetic", evidence=["fixture"], level=0), True)["items"][0]["id"]


def row(key, title, content, confidence=0.9):
    return dict(id=key, title=title, content=content, level=2,
                confidence=confidence, importance=confidence, relations=[],
                tags=[], entities=[], validation="verified")


def test_empty_vault():
    assert call("context_retrieve", {})["items"] == []
    assert call("memory_search", {"query": "SQLite"})["items"] == []


def test_zero_budget():
    critical()
    result = call("context_retrieve", {"query": "SQLite", "budget": 0})
    assert result["ok"] and not result["items"] and "cero" in result["message"]


def test_pinned_handle_and_omission():
    key = critical()
    result = call("context_retrieve", {"budget": 64})
    assert result["items"][0]["id"] == key
    assert "1 solo ID" in result["message"]
    assert tokens(dump(result["items"])) <= 64
    result = call("context_retrieve", {"budget": 1})
    assert not result["items"] and "1 omitidas" in result["message"]


def test_read_budget():
    key = critical()
    result = call("memory_get", {"id": key, "budget": 64})
    assert not result["ok"] and not result["items"]
    assert call("memory_get", {"id": key})["items"][0]["content"]
    assert call("memory_get", {"id": key, "budget": 4096})["ok"]


def test_accented_late_evidence():
    with sqlite3.connect(":memory:") as db:
        index = Index(db)
        index.put(row("one", "Nota", "relleno " * 60 + " Migración confirmada mediante PostgreSQL."))
        assert "Migración" in index.search("migracion", mode="B")[0]["summary"]


def test_oversized_duplicate_does_not_hide_shorter_result():
    with sqlite3.connect(":memory:") as db:
        index = Index(db)
        body = "SQLite shared words for tests"
        index.put_many([row("a", "SQLite " * 24, body, 1), row("b", "B", body, .5)])
        assert index.search("SQLite", mode="F")[0]["id"] == "a"
        assert index.search("SQLite", mode="F", budget=40)[0]["id"] == "b"


def test_empty_index_skips_embedding(monkeypatch):
    from vec2context import retrieval

    def forbidden(*args):
        pytest.fail("Empty index should not embed query")

    monkeypatch.setattr(retrieval, "_embed", forbidden)
    with sqlite3.connect(":memory:") as db:
        assert not Index(db).search("SQLite")


def test_zero_budget_skips_vault(monkeypatch):
    from vec2context.store import Vault

    def forbidden(*args, **kwargs):
        pytest.fail("Zero budget should not open the vault")

    monkeypatch.setattr(Vault, "open", forbidden)
    assert call("context_retrieve", {"budget": 0})["ok"]
