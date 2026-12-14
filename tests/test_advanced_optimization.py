import random
import sqlite3

import pytest

from vec2context.api import same
from vec2context.dedup import CandidateIndex, features
from vec2context.retrieval import Index, _hash_embedding, _mean_pool, _window_ranges
from vec2context.experimental_routing import search_routed
from vec2context.experimental_vectors import HNSWVectors
from vec2context.store import Draft, Vault


def draft(title, content, **fields):
    return Draft(title=title, content=content, source="synthetic", evidence=["fixture"], **fields)


def test_prefix_filter_has_no_false_negatives():
    rng = random.Random(913)
    universe = [f"word{i:03d}" for i in range(140)]
    notes = []
    for i in range(45):
        body = rng.sample(universe, rng.randrange(13, 130))
        notes.append(draft(f"Subject {i}", " ".join(body)))
        notes.append(draft(f"Variation {i}", " ".join(body[1:] + ["other"])))
    notes.extend([draft("API port", "Production listens on port 7000"),
                  draft("Puerto API", "Production listens on port 9000"),
                  draft("API port", "A completely different body")])
    index = CandidateIndex(notes)
    prepared = [(note, features(note)) for note in notes]
    for incoming, f in prepared:
        selected = {id(d) for d, _ in index.candidates(f)}
        for old, g in prepared:
            if same(incoming, old) or f.title == g.title or (
                f.policy and g.policy and f.policy[0] == g.policy[0]
            ):
                assert id(old) in selected


def test_large_vault_duplicate_and_external_edit(monkeypatch, tmp_path):
    from vec2context import call
    from vec2context.store import Record

    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "dedup")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    vault = Vault()
    body = " ".join(f"fixtureword{i}" for i in range(40))
    with vault.open():
        for i in range(128):
            d = draft(f"Synthetic {i}", f"Unrelated material number {i} distinct topic")
            vault.save(Record(**d.model_dump(), id=f"{i:032x}", project=vault.project,
                              user=vault.user, created="2026-01-01", updated="2026-01-01", version=1))
    original = draft("Long note", body)
    first = call("memory_store", original.model_dump())
    assert first["ok"]
    near = draft("Other note", body + " addition")
    assert not call("memory_store", near.model_dump())["ok"]
    key = first["items"][0]["id"]
    path = vault.root / f"{key}.md"
    path.write_text(path.read_text().replace(body, "An edited independent synthetic fact"))
    assert call("memory_store", near.model_dump())["ok"]


def row(key, title, body, tags=(), level=2):
    return dict(id=key, title=title, content=body, tags=list(tags), entities=[],
                level=level, confidence=.9, importance=.7, relations=[], validation="verified")


def test_field_boundaries_in_digest(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    with sqlite3.connect(":memory:") as db:
        i = Index(db)
        i.put(row("one", "Alpha\nBeta", "Gamma"))
        i.put(row("one", "Alpha", "\nGamma", ["Beta"]))
        assert i._card("one", None)[1:3] == ("Alpha", "\nGamma")


def test_adaptive_windows_cover_every_token():
    text = "x " * 210 + "\n\n" + "y " * 240 + "\n# Heading\n" + "z " * 400
    offsets = [(0, 0)] + [(9+i, 10+i) for i in range(len(text))] + [(0, 0)]
    stop = len(offsets) - 1
    for adaptive in (False, True):
        ranges = list(_window_ranges(offsets, text, 1, stop, adaptive))
        assert ranges[0][0] == 1 and ranges[-1][1] == stop
        assert all(0 < end-start <= 256 for start, end in ranges)
        assert all(b[0] == a[1]-32 for a,b in zip(ranges, ranges[1:]))
    assert list(_window_ranges(offsets, text, 1, stop, True)) != list(
        _window_ranges(offsets, text, 1, stop, False))


def test_pool_equivalence_and_invalid():
    np = pytest.importorskip("numpy")
    hidden = np.random.default_rng(19).normal(size=(8,512,384)).astype(np.float32)
    lengths = [2, 17, 50, 128, 256, 300, 500, 512]
    mask = (np.arange(512)[None,:] < np.array(lengths)[:,None])[:,:,None].astype(np.float32)
    old = (hidden * mask).sum(1) / mask.sum(1)
    old /= np.linalg.norm(old, axis=1, keepdims=True)
    assert np.allclose(_mean_pool(hidden, lengths), old, atol=1e-6, rtol=1e-6)
    with pytest.raises(ValueError):
        _mean_pool(np.zeros((1, 2, 3), dtype=np.float32), [2])


def test_topic_routing_and_fallback(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    with sqlite3.connect(":memory:") as db:
        i = Index(db)
        i.put_many([row("one", "API storage", "SQLite WAL configured", ["api storage"]),
                    row("two", "UI styling", "Use CSS modules", ["ui styling"]),
                    row("three", "Untagged", "Rare zebracode evidence")])
        result, route = search_routed(i, "api storage SQLite")
        assert route == "topic" and result[0]["id"] == "one"
        result, route = search_routed(i, "zebracode")
        assert route == "global" and result[0]["id"] == "three"
        assert not i.search("zebracode", allowed=["one"], mode="B")


@pytest.mark.parametrize("quantized", [False, True])
def test_hnsw_lifecycle(quantized, tmp_path):
    pytest.importorskip("catboost")
    path = tmp_path / "ann.sqlite"
    db = sqlite3.connect(path)
    adapter = HNSWVectors(db, minimum=4, quantized=quantized)
    for i in range(50):
        adapter.put(str(i), i % 2, _hash_embedding(f"marker{i} unique synthetic"), 0)
    adapter.put("12", 0, _hash_embedding("special second window"), 100)
    db.commit()
    query = _hash_embedding("special second window")
    first = adapter.nearest(query, 0, 3)[0]
    assert first[0] == "12" and first[2] == 100 and first[3]
    assert 0 in adapter._graphs
    assert all(row[0] != "12" for row in adapter.nearest(query, 1, 3))
    adapter.delete("12")
    assert all(row[0] != "12" for row in adapter.nearest(query, 0, 3))
    db.rollback()
    assert adapter.nearest(query, 0, 3)[0][0] == "12"
    with sqlite3.connect(path) as external:
        external.execute("DELETE FROM embeddings WHERE id='12'")
    assert all(row[0] != "12" for row in adapter.nearest(query, 0, 3))
    db.close()


def test_single_character_hash_terms():
    assert _hash_embedding("C") != _hash_embedding("R")
    assert _hash_embedding("C") != _hash_embedding("")


def test_quantize_uses_full_range():
    np = pytest.importorskip("numpy")
    from vec2context.experimental_vectors import quantize

    values = np.array([-0.2, 0.1, 0, 0.2], dtype=np.float32)
    result = quantize(values)
    assert result.dtype == np.int8
    assert result.tolist() == [-127, 64, 0, 127]


def test_fifo_lock_rejected(monkeypatch, tmp_path):
    import os

    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "lock-fixture")
    vault = Vault()
    os.mkfifo(vault.root / "lock")
    with pytest.raises(ValueError, match="Bloqueo inválido"):
        with vault.open():
            pytest.fail("Invalid lock accepted")


def test_generative_scorer(tmp_path):
    from benchmarks.generative import score, write_rows

    labels, answers = tmp_path / "labels.jsonl", tmp_path / "answers.jsonl"
    write_rows(labels, [dict(id="a", method="hybrid", expected="SQLite", estimated_context_tokens=50),
                        dict(id="b", method="hybrid", expected="UNKNOWN", estimated_context_tokens=1)])
    write_rows(answers, [dict(id="a", answer="sqlite"), dict(id="b", answer="wrong")])
    result = score(labels, answers)["hybrid"]
    assert result["exact_match"] == 0.5 and result["negative_abstention"] == 0
    write_rows(answers, [dict(id="a", answer="SQLite")])
    with pytest.raises(ValueError):
        score(labels, answers)
