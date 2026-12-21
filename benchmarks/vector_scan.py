"""Measure paired exact SQLite scans on disk and check every returned tuple."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from vec2context.retrieval import SQLiteVectors, _embed

GROUPED = """SELECT id, max(1-vec_distance_cosine(v,?)) AS sim,offset,count(*)>1
             FROM embeddings WHERE (? IS NULL OR level=?) GROUP BY id ORDER BY sim DESC,id LIMIT ?"""


def run(size=10000, samples=40):
    with (
        TemporaryDirectory() as directory,
        closing(sqlite3.connect(Path(directory) / "scan.db")) as db,
    ):
        vectors = SQLiteVectors(db)
        for i in range(size):
            vectors.put(f"{i:032x}", 2, _embed(None, [f"marker{i}"])[0], 0)
        for multi, hint in [(False, True), (True, True), (True, False)]:
            vectors.single_window = hint
            if multi:
                # Last ID makes the offset guard inspect the full covering index.
                vectors.put(f"{size - 1:032x}", 2, _embed(None, ["marker0"])[0], 512)
            db.commit()
            times = [[], []]
            plans = []
            for i in range(samples + 4):
                q = _embed(None, [f"marker{i % size}"])[0]
                if i == 0:
                    statements = []
                    db.set_trace_callback(statements.append)
                    vectors.nearest(q, None, 30)
                    db.set_trace_callback(None)
                    plans = [
                        [r[-1] for r in db.execute("EXPLAIN QUERY PLAN " + sql)]
                        for sql in statements
                    ]
                results = []
                for j in (i % 2, 1 - i % 2):
                    start = perf_counter()
                    row = (
                        vectors.nearest(q, None, 30)
                        if j
                        else db.execute(GROUPED, (q, None, None, 30)).fetchall()
                    )
                    times[j].append((perf_counter() - start) * 1000)
                    results.append(row)
                if results[0] != results[1]:
                    raise AssertionError("Exact neighbor tuples changed")
            yield dict(
                notes=size,
                multi=multi,
                hint=hint,
                samples=samples,
                plans=plans,
                grouped_ms=median(times[0][4:]),
                current_ms=median(times[1][4:]),
            )


if __name__ == "__main__":
    print(json.dumps(list(run()), indent=2))
