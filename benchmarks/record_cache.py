"""Compare synthetic vault openings in separate checkouts, no real memories."""

import argparse
import json
import os
import platform
import sqlite3
import tempfile
from statistics import median
from time import perf_counter

from vec2context.api import call
from vec2context.store import Record, Vault, dump


def timed(fn, repeats=9):
    samples = []
    for _ in range(repeats):
        start = perf_counter()
        fn()
        samples.append(1000 * (perf_counter() - start))
    return round(median(samples), 3)


def bench(n):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["VEC_HOME"] = tmp
        os.environ["VEC_PROJECT"] = "synthetic-record-cache"
        v = Vault()
        # Setup is not timed. Write the same Markdown format without fsync per
        # synthetic fixture; real memory_get below still exercises production I/O.
        for i in range(n):
            record = Record(
                id=f"{i:032x}", title=f"Module {i}",
                content=f"Synthetic marker{i} contains database and SQLite details.",
                source="benchmark", evidence=["synthetic"], version=1,
                created="2026-01-01", updated="2026-01-01",
                project=v.project, user=v.user,
            )
            meta = record.model_dump()
            body = meta.pop("content")
            (v.root / (record.id + ".md")).write_text(
                "---\n" + dump(meta) + "\n---\n" + body + "\n", encoding="utf8"
            )
        with v.open():
            pass

        def open_vault():
            with Vault().open() as current:
                assert len(current.docs) == n

        def query():
            result = call("memory_search", {"query": "marker0", "limit": 1})
            assert result["ok"] and result["items"][0]["id"] == "0" * 32

        def touch():
            assert call("memory_get", {"id": "0" * 32})["ok"]

        # Disable/enable between runs to measure the first validation separately.
        # Earlier checkouts ignore the setting, providing a control.
        def cold():
            os.environ["VEC_RECORD_CACHE"] = "0"
            open_vault()
            os.environ["VEC_RECORD_CACHE"] = "1"

        first_samples = []
        for _ in range(5):
            cold()
            start = perf_counter()
            open_vault()
            first_samples.append(1000 * (perf_counter() - start))
        first = round(median(first_samples), 3)
        return {
            "cold_open_ms": first,
            "warm_open_ms": timed(open_vault),
            "warm_query_ms": timed(query),
            "warm_memory_get_ms": timed(touch),
            "cache_disabled_open_ms": timed(cold),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 500, 2000])
    args = parser.parse_args()
    os.environ.pop("VEC_E5_DIR", None)
    print(json.dumps({
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "sizes": {n: bench(n) for n in args.sizes},
    }, indent=2))
