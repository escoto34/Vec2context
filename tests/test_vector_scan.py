from contextlib import closing
import sqlite3

from vec2context.retrieval import SQLiteVectors, _embed


def test_single_window_matches_grouped_and_switches_back():
    with closing(sqlite3.connect(":memory:")) as db:
        vectors = SQLiteVectors(db, single_window=True)
        q, other = _embed(None, ["marker", "other"])
        assert vectors.nearest(q, None, 5) == []
        for key, value in (("b", q), ("a", q), ("c", other)):
            vectors.put(key, 2, value, 0)
        for k in (0, 1, 3, 20):
            assert vectors.nearest(q, None, k) == vectors.nearest(q, 2, k)
        assert vectors.nearest(q, None, 1)[0][0] == "a"
        assert [r[0] for r in vectors.nearest(q, None, 3, allowed=["b"])] == ["b"]
        vectors.put("c", 2, q, 92)
        rows = vectors.nearest(q, None, 3)
        assert rows == vectors.nearest(q, 2, 3)
        assert {key: (offset, multi) for key, _, offset, multi in rows}["c"] == (92, 1)
        vectors.delete("c")
        assert vectors.nearest(q, None, 3) == vectors.nearest(q, 2, 3)


def test_fast_path_is_only_a_hash_backend_hint(tmp_path, monkeypatch):
    from vec2context.retrieval import Index

    with closing(sqlite3.connect(":memory:")) as db:
        monkeypatch.delenv("VEC_E5_DIR", raising=False)
        assert Index(db).vectors.single_window
        for name in ("model.onnx", "tokenizer.json"):
            (tmp_path / name).touch()
        monkeypatch.setenv("VEC_E5_DIR", str(tmp_path))
        assert not Index(db).vectors.single_window
        assert not SQLiteVectors(db).single_window
