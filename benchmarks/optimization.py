"""Synthetic component benchmark; run with PYTHONPATH pointing at each checkout."""

import json
import os
import platform
import sqlite3
import tempfile
from statistics import median
from time import perf_counter
from types import SimpleNamespace

from vec2context import api
from vec2context.retrieval import Index
from vec2context.store import Record, Vault


def timed(fn, repeats=5):
    fn()
    samples = []
    for _ in range(repeats):
        start = perf_counter()
        fn()
        samples.append(1000 * (perf_counter() - start))
    return round(median(samples), 3)


def duplicate(n):
    notes = [
        SimpleNamespace(
            title=f"Topic {i}",
            content=" ".join(f"feature{i}word{j}" for j in range(30)),
        )
        for i in range(n)
    ]
    result = {}
    for size in (5, 50):
        incoming = SimpleNamespace(
            title="Incoming", content=" ".join(f"incoming{j}" for j in range(size))
        )

        def run():
            matcher = getattr(api, "_DuplicateMatcher", None)
            if matcher:
                prepared = matcher(incoming)
                return sum(prepared.matches(n, api.normalized(n.title)) for n in notes)
            return sum(api.same(incoming, n) for n in notes)

        assert run() == 0
        result[f"incoming_{size}_terms_ms"] = timed(run)
    return result


def vault(n):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["VEC_HOME"] = tmp
        os.environ["VEC_PROJECT"] = "synthetic-benchmark"
        v = Vault()
        with v.open():
            for i in range(n):
                v.save(
                    Record(
                        id=f"{i:032x}", title=f"Topic {i}",
                        content=f"Synthetic record {i} with distinct details about SQLite.",
                        source="benchmark", evidence=["synthetic"], version=1,
                        created="2026-01-01", updated="2026-01-01",
                        project=v.project, user=v.user,
                    )
                )

        def read():
            with Vault().open() as current:
                assert len(current.docs) == n

        def touch():
            with Vault().open() as current:
                d = current.docs["0" * 32]
                current.save(d.model_copy(update={"uses": d.uses + 1}))

        return {"read_ms": timed(read), "usage_write_ms": timed(touch)}


def retrieval(n):
    db = sqlite3.connect(":memory:")
    try:
        index = Index(db)
        docs = [
            dict(
                id=f"{i:032x}", title=f"Topic {i}",
                content=("Detalle único " + f"note{i} " * 10) * 80
                + " SQLite WAL database migration catalogue integration timeout cache proxy.",
                tags=[], entities=[], confidence=0.9, importance=0.7,
                level=i % 5, relations=[], validation="verified",
            )
            for i in range(n)
        ]
        index.put_many(docs)
        query = "sqlite wal database migration catalogue integration timeout cache proxy"

        def run():
            return index.search(query, budget=4096, limit=25, mode="B")

        items = run()
        return {"bm25_search_ms": timed(run, 15), "items": len(items)}
    finally:
        db.close()


if __name__ == "__main__":
    os.environ.pop("VEC_E5_DIR", None)
    print(json.dumps({
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "duplicate_1000": duplicate(1000), "vault_500": vault(500),
        "retrieval_200": retrieval(200),
    }, indent=2))
