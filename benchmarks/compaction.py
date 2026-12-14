"""Benchmark phase 7 with synthetic notes and vectors; no real sessions."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from vec2context import call
from vec2context.store import Draft, Record, Vault, stamp
from vec2context.retrieval import SQLiteVectors


def timing(fn, count=15):
    samples = []
    for i in range(count):
        start = perf_counter()
        fn(i)
        samples.append((perf_counter() - start) * 1000)
    return {"p50_ms": median(samples), "p95_ms": sorted(samples)[max(0, (95 * count + 99) // 100 - 1)], "n": count}


def checkpoint_bench(root, count):
    result = {}
    for route in ("memory_store", "context_checkpoint"):
        os.environ.update(VEC_HOME=str(root / route), VEC_PROJECT=f"synthetic-{count}")
        vault = Vault()
        now = stamp()
        with vault.open(index=False):
            for i in range(count):
                vault.save(Record(**Draft(title=f"Note {i}", content=f"Unique synthetic note {i} about SQLite configuration.",
                                          source="fixture", evidence=["synthetic"]).model_dump(),
                                  user=vault.user, project=vault.project, id=f"{i:032x}",
                                  created=now, updated=now, version=1))
        call("memory_stats", {})
        call("memory_stats", {})
        keys = []

        def save(i):
            args = dict(title=f"Checkpoint {i}", content=f"Work item {i} needs integration tests before deployment.",
                        level=1, source="fixture", evidence=["synthetic"])
            if route == "context_checkpoint":
                args["operation"] = uuid4().hex
            row = call(route, args)
            assert row["ok"], row
            keys.append(row["items"][0]["id"])

        result[route] = timing(save)
        start = perf_counter()
        assert call("memory_search", {"query": "integration tests"})["items"]
        result[route]["first_search_after_writes_ms"] = (perf_counter() - start) * 1000
        key = keys[-1]
        result[route]["resume"] = timing(lambda _: call("context_resume", {"id": key}))
    return result


def ann_bench(path, count=1000, queries=8):
    import numpy as np
    from vec2context.experimental_vectors import HNSWVectors, drop_shared

    rng = np.random.default_rng(42)
    matrix = rng.normal(size=(count, 384)).astype("<f4")
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    vectors = matrix[:queries].copy() + rng.normal(0, .02, size=(queries, 384)).astype("<f4")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    with closing(sqlite3.connect(path)) as db, db:
        index = HNSWVectors(db, shared=True)
        for i, vector in enumerate(matrix):
            index.put(str(i), 2, vector.tobytes(), 0)
    truth = []
    output = {"vectors": count, "queries": queries, "dimensions": 384}
    for mode in ("exact", "hnsw_rebuild", "hnsw_shared"):
        drop_shared()
        latencies, recalls = [], []
        for i, vector in enumerate(vectors):
            start = perf_counter()
            with closing(sqlite3.connect(path)) as db:
                adapter = SQLiteVectors(db) if mode == "exact" else HNSWVectors(db, shared=mode == "hnsw_shared")
                rows = adapter.nearest(vector.tobytes(), None, 10)
            latencies.append((perf_counter() - start) * 1000)
            ids = {row[0] for row in rows}
            if mode == "exact":
                truth.append(ids)
            else:
                recalls.append(len(ids & truth[i]) / 10)
        output[mode] = dict(first_ms=latencies[0], warm_p50_ms=median(latencies[1:]),
                            recall_at_10=mean(recalls) if recalls else 1.0)
    drop_shared()
    return output


def main():
    for name in ("VEC_E5_DIR", "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION", "VEC_VECTOR_BACKEND"):
        os.environ.pop(name, None)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        result = {"checkpoint": {str(n): checkpoint_bench(root / str(n), n) for n in (100, 500)},
                  "ann": ann_bench(root / "ann.sqlite")}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
