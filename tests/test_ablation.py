from contextlib import closing
import sqlite3

import pytest

from benchmarks.ablation import EDITS, fixtures, measure, variant
from vec2context import retrieval


@pytest.fixture
def linked(monkeypatch):
    for key in ("VEC_E5_DIR", "VEC_CODE_TERMS", "VEC_MMR"):
        monkeypatch.delenv(key, raising=False)
    _, docs, cases = next(row for row in fixtures(None) if row[0] == "linked")
    with closing(sqlite3.connect(":memory:")) as db:
        index = retrieval.Index(db)
        index.put_many(docs.values())
        yield index, cases


def test_ablations_are_local(linked):
    index, cases = linked
    original = retrieval.Index.search
    baseline = measure(original, index, cases)[0]
    for name in EDITS:
        method = variant(name)
        assert method is not original
        measure(method, index, cases[:1])
    assert retrieval.Index.search is original
    assert measure(original, index, cases)[0] == baseline


def test_controls_detect_missing_evidence(linked):
    index, cases = linked

    def metrics(*off):
        return measure(variant(*off), index, cases)[1]

    full = metrics()
    assert full["recall"] == 1
    assert metrics("links")["recall"] == 0.5
    assert full["visible"] == len(cases)
    assert metrics("accent")["visible"] == metrics("snippets")["visible"] == 0
    assert metrics("dedup")["tokens"] > full["tokens"]


def test_measure_rejects_invalid_rows():
    with pytest.raises(ValueError, match="Invalid result"):
        measure(lambda *_: [{"id": "x"}] * 2, None, [("q", {"x"}, None)])


def test_one_result_skips_duplicate_tokenization(linked, monkeypatch):
    index, cases = linked
    original = retrieval.terms
    lengths = []

    def tracked(text):
        lengths.append(len(text))
        return original(text)

    monkeypatch.setattr(retrieval, "terms", tracked)
    assert len(index.search(cases[0][0], limit=1)) == 1
    assert max(lengths) < 400


def test_adaptive_rescue_is_scoped(monkeypatch):
    for key in ("VEC_E5_DIR", "VEC_MMR", "VEC_ADAPTIVE_CUTOFF"):
        monkeypatch.delenv(key, raising=False)
    template = next(iter(next(fixtures(None))[1].values()))
    with closing(sqlite3.connect(":memory:")) as db:
        index = retrieval.Index(db)
        index.put_many(
            [
                dict(
                    template,
                    id="a",
                    title="compare database migrations",
                    content="Compare database migrations today",
                ),
                dict(
                    template,
                    id="b",
                    title="legacy",
                    content="Database migrations "
                    + " ".join(f"field{i}" for i in range(150)),
                    level=3,
                ),
            ]
        )
        query = "compare database migrations"
        assert [r["id"] for r in index.search(query)] == ["a"]
        monkeypatch.setenv("VEC_ADAPTIVE_CUTOFF", "1")
        assert [r["id"] for r in index.search(query)] == ["a", "b"]
        assert [r["id"] for r in index.search(query, allowed=["a"])] == ["a"]
        assert [r["id"] for r in index.search(query, level=template["level"])] == ["a"]
        assert [r["id"] for r in index.search(query, limit=1)] == ["a"]


def test_same_body_without_terms_keeps_distinct_titles(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    template = next(iter(next(fixtures(None))[1].values()))
    with closing(sqlite3.connect(":memory:")) as db:
        index = retrieval.Index(db)
        index.put_many(
            [
                dict(template, id=k, title=f"Signal {k}", content="the and the and")
                for k in "ab"
            ]
        )
        assert len(index.search("signal")) == 2


def test_adaptive_skips_single_word_distractions(monkeypatch):
    from benchmarks.adaptive_reader import tasks

    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    for flag, prompt, expected in tasks():
        if flag and "Missing storage setting 13" in prompt:
            assert expected[-1] == "UNKNOWN"
            assert "Storage engine" not in prompt
            return
    pytest.fail("Missing negative control")


def test_unicode_and_dedup_equivalence():
    import random
    import re
    import unicodedata

    rng = random.Random(45)
    for _ in range(250):
        text = "".join(rng.choices("Az\u034f\u0301_ﬄ日한🌏Ü3ß \tإΣ", k=64))
        folded = unicodedata.normalize("NFKD", text.casefold())
        plain = "".join(c for c in folded if not unicodedata.combining(c))
        assert retrieval.terms(text) == [
            w for w in re.findall(r"[^\W_]+", plain) if w not in retrieval._STOP
        ]
    for n in range(51):
        for m in range(51):
            left, right = set(range(n)), set(range(m))
            expected = len(left & right) >= 0.9 * max(1, len(left | right))
            assert retrieval._near_duplicate(left, right) == expected
