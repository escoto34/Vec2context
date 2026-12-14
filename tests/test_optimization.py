import json
import random
import sqlite3
from types import SimpleNamespace

import pytest

from vec2context import retrieval
from vec2context.api import _DuplicateMatcher, normalized, same
from vec2context.retrieval import Index, terms, tokens
from vec2context.store import Record, Vault


def legacy_same(a, b):
    x, y = set(terms(a.content)), set(terms(b.content))
    return normalized(a.content) == normalized(b.content) or (
        len(x) > 12
        and len(x & y) / len(x | y) > 0.94
        and normalized(a.title) != normalized(b.title)
    )


def test_duplicate_matcher_equivalence():
    rng = random.Random(42)
    notes = [
        SimpleNamespace(
            title=f"Title {i % 4}",
            content=" ".join(rng.sample([f"word{j}" for j in range(60)], n)),
        )
        for i, n in enumerate([5, 12, 13, 16, 17, 30, 50, 60] * 8)
    ]
    notes += [
        SimpleNamespace(title="Title 0", content=notes[-1].content.upper()),
        SimpleNamespace(title="Other", content=notes[-1].content + " extra"),
        SimpleNamespace(title=notes[-1].title, content=notes[-1].content + " extra"),
    ]
    for a in notes:
        matcher = _DuplicateMatcher(a)
        for b in notes:
            expected = legacy_same(a, b)
            assert matcher.matches(b, normalized(b.title)) == expected
            assert same(a, b) == expected


def record(v, i):
    return Record(
        id=f"{i:032x}", title=f"Topic {i}",
        content=f"Unique synthetic detail marker{i} for SQLite.",
        source="test", evidence=["synthetic"], version=1,
        created="2026-01-01", updated="2026-01-01",
        project=v.project, user=v.user,
    )


def test_dirty_sync_and_recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "test-optimization")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    calls = []
    original = Index.put_many

    def traced(index, docs):
        docs = list(docs)
        calls.append([d["id"] for d in docs])
        return original(index, docs)

    monkeypatch.setattr(Index, "put_many", traced)
    v = Vault()
    with v.open():
        a, b = record(v, 1), record(v, 2)
        v.save(a)
        v.save(b)
    assert calls == [[], [a.id, b.id]]
    calls.clear()
    with v.open():
        assert v.index.search("marker1", mode="B")[0]["id"] == a.id
    assert calls == [[]]  # No second reconciliation on reads.
    calls.clear()
    with v.open():
        v.save(a.model_copy(update={"content": "Edited unique alphamarker SQLite."}))
        v.remove(b.id)
    assert calls == [[], [a.id]]
    with v.open():
        assert not v.index.search("marker2", mode="B")
        assert v.index.search("alphamarker", mode="B")[0]["id"] == a.id
        v.save(v.docs[a.id].model_copy(update={"status": "obsolete"}))
    with v.open():
        assert not v.index.search("alphamarker", mode="B")
        v.save(a)
    # External changes remain visible on the next locked opening.
    path = v.root / (a.id + ".md")
    path.write_text(path.read_text().replace("marker1", "manualmarker"))
    with v.open():
        assert v.index.search("manualmarker", mode="B")[0]["id"] == a.id
    # Markdown survives a rolled-back index transaction; next open repairs it.
    with pytest.raises(RuntimeError):
        with v.open():
            v.save(record(v, 3))
            raise RuntimeError("synthetic interruption")
    with v.open():
        assert v.index.search("marker3", mode="B")[0]["id"] == record(v, 3).id


def test_budget_and_snippet_unicode(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    with sqlite3.connect(":memory:") as db:
        index = Index(db)
        docs = [
            dict(
                id=str(i), title=f"Título {i} 😃",
                content="relleno " * 35 + f' WAL "SQLite" café 🍎 item{i}',
                level=2, confidence=0.9, importance=0.7,
                tags=[], entities=[], relations=[], validation="verified",
            )
            for i in range(8)
        ]
        index.put_many(docs)
        found = index.search("sqlite wal", budget=4096, mode="B")
        assert len(found) == 8
        assert all('WAL "SQLite" café 🍎' in x["summary"] for x in found)
        for budget in range(1, 500):
            items = index.search("sqlite wal", budget=budget, mode="B")
            assert tokens(json.dumps(items, ensure_ascii=False)) <= budget
            assert items == found[:len(items)]


def test_embedding_batches_are_bounded(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    generated = encoded = 0
    original = retrieval._embed

    def windows(directory, text):
        nonlocal generated
        for offset in range(40):
            generated += 1
            yield offset, text

    def embed(directory, inputs):
        nonlocal encoded
        assert len(inputs) <= 8
        assert generated - encoded == len(inputs)
        encoded += len(inputs)
        return original(directory, inputs)

    monkeypatch.setattr(retrieval, "_windows", windows)
    monkeypatch.setattr(retrieval, "_embed", embed)
    with sqlite3.connect(":memory:") as db:
        index = Index(db)
        index.put(dict(
            id="note", title="Test", content="Test synthetic note",
            level=2, confidence=0.9, importance=0.7,
            tags=[], entities=[], relations=[], validation="verified",
        ))
        assert generated == encoded == 40
        assert db.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] == 40
