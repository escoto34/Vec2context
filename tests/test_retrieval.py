import sqlite3
import json
import os
import pytest
from vec2context.retrieval import Index, tokens


def row(key="1", **attrs):
    return dict(
        dict(
            id=key,
            title="Migración",
            content="Cambiar el catálogo SQLite a WAL",
            entities=["dbus"],
            tags=["pymes"],
            importance=0.7,
            confidence=0.8,
            level=2,
            relations=[],
            validation="verified",
        ),
        **attrs,
    )


@pytest.fixture()
def index(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    db = sqlite3.connect(":memory:")
    yield Index(db)
    db.close()


def test_terms(index):
    index.put(row())
    for q in ("migracion", "catalogo", "sqlite", "DBus", "pymes", '* "` / WAL'):
        assert index.search(q)[0]["id"] == "1"
    for q in ("unknownxyz", "", "hello", "(*^^)"):
        assert not index.search(q)
    assert not index.search("SQLite", budget=1)
    assert not index.search("SQLite", level=1)
    assert not index.search("SQLite", limit=0)


def test_relations(index):
    index.put_many(
        [
            row(relations=["2"]),
            row(
                "2", title="CI", content="Los cambios requieren dos revisiones", level=4
            ),
            row("3"),
            row("4", confidence=0.1),
            row("5", validation="hypothesis"),
        ]
    )
    found = index.search("sqlite", budget=180)
    assert [x["id"] for x in found] == ["1", "2"]
    assert tokens(json.dumps(found, ensure_ascii=False)) <= 180
    assert len(index.search("sqlite", level=2)) == 1
    assert len(index.search("sqlite", mode="B")) == 2


def test_index(index):
    index.put(row())
    index.put(row(importance=0.95))
    assert len(index.search("sqlite", mode="C")) == 1
    index.put(row(content="Revisar los permisos de ejecución"))
    assert not index.search("sqlite")
    index.delete("1")
    assert not index.search("permisos")
    index.put(row())
    index.clear()
    assert not index.search("sqlite")


@pytest.mark.skipif(not os.getenv("VEC_E5_DIR"), reason="requires local E5")
def test_e5(monkeypatch):
    db = sqlite3.connect(":memory:")
    i = Index(db)
    doc = row(
        title="Local", content="Cuando llueve viajo en el metro", tags=[], entities=[]
    )
    i.put(doc)
    assert i.search("how do I travel when it rains", mode="C")
    assert not i.search("coffee grinder")
    monkeypatch.delenv("VEC_E5_DIR")
    j = Index(db)
    assert i.fingerprint != j.fingerprint
    j.put(doc)
    assert j.search("metro")
    db.close()


def test_sqlite_purge(monkeypatch, tmp_path):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA secure_delete=ON")
    index = Index(db)
    marker = "CanaryForDocumentPurge"
    index.put(row(content=marker))
    db.commit()
    assert marker.encode().lower() in path.read_bytes().lower()
    index.delete("1")
    db.commit()
    assert not db.execute("SELECT 1 FROM embeddings").fetchone()
    db.close()
    assert marker.encode().lower() not in path.read_bytes().lower()


def test_legacy_embedding_schema(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE embeddings(id TEXT PRIMARY KEY,level INTEGER,v BLOB)")
    db.execute("INSERT INTO embeddings VALUES('original',3,x'00')")
    Index(db)
    assert db.execute("SELECT id,level,v,offset FROM embeddings").fetchall() == [
        ("original", 3, b"\0", 0)
    ]
    Index(db)
    db.close()


@pytest.mark.skipif(not os.getenv("VEC_E5_DIR"), reason="requires local E5")
def test_late_evidence(tmp_path):
    path = tmp_path / "long.sqlite"
    db = sqlite3.connect(path)
    i = Index(db)
    body = (
        "Se registraron pagos mensuales en la contabilidad. " * 90
        + "\n"
        + "Cuando llueve viajo en el metro. " * 10
    )
    i.put(row(title="Diario", level=3, tags=[], entities=[], content=body))
    db.commit()
    db.close()
    db = sqlite3.connect(path)
    i = Index(db)
    assert db.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] > 1
    query = "¿Cómo viajo cuando llueve?"
    hits = i.search(query, mode="C")
    assert i.search("how do I travel when it rains", mode="C")[0]["id"] == "1"
    assert i.search("how do I travel when it rains")[0]["id"] == "1"
    assert len(hits) == 1 and "metro" in hits[0]["summary"]
    assert not i.search("coffee grinder", mode="C")
    assert not i.search(query, level=2)
    i.put(
        row(
            title="Diario",
            level=3,
            tags=[],
            entities=[],
            content="Se registraron pagos mensuales.",
        )
    )
    assert db.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] == 1
    assert not i.search(query, mode="C")
    i.delete("1")
    assert not db.execute("SELECT * FROM embeddings").fetchall()
    db.close()


def test_upgrade_rollback(monkeypatch):
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE embeddings(id TEXT PRIMARY KEY,level INTEGER,wrong BLOB)")
    with pytest.raises(sqlite3.OperationalError):
        Index(db)
    assert [r[1] for r in db.execute("pragma table_info(embeddings)")] == [
        "id",
        "level",
        "wrong",
    ]
    db.close()


def test_identifier_expansion_preserves_late_window_anchor(monkeypatch):
    from vec2context import retrieval

    monkeypatch.setenv("VEC_CODE_TERMS", "1")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    body = "prefix " * 40 + "late marker"
    def windows(directory, text):
        yield text.index("late marker"), "late marker"

    monkeypatch.setattr(retrieval, "_windows", windows)
    db = sqlite3.connect(":memory:")
    try:
        idx = Index(db)
        idx.put(row(title="ReadPolicyConfig", tags=["tag\nname"], content=body))
        assert idx.search("late marker", mode="C")[0]["summary"] == "late marker"
    finally:
        db.close()
