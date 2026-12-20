"""Compare forced manifest lookups against interval transitions on Linux."""
import json
import os
import sqlite3
import statistics
import tempfile
import time
from unittest.mock import patch

from vec2context import store
from vec2context.store import Record, Vault


def run(size=200, repeats=15):
    with tempfile.TemporaryDirectory() as root, patch.dict(
        os.environ, VEC_HOME=root, VEC_PROJECT="validity-fixture", VEC_FS_EVENTS="1",
        VEC_RECORD_CACHE="1", VEC_VECTOR_BACKEND="exact", VEC_E5_DIR="",
    ), patch.object(store, "validity_clock", return_value="2030-01-01T00:00:00+00:00"):
        with Vault().open(index=False) as v:
            for i in range(size):
                v.save(Record(id=f"{i:032x}", title="Timed", content=f"Verify policy item {i}",
                              evidence=["test"], source="test", version=1, user=v.user,
                              project=v.project, updated="2029-01-01T00:00:00Z",
                              created="2029-01-01T00:00:00Z", valid_until="2031-01-01T00:00:00Z"))
        with Vault().open() as v:
            if not v._cache.watch or len(v._cache.timed) != size:
                raise RuntimeError("Requires Linux events and a complete record cache")
        connect = sqlite3.connect
        lookups = 0

        def trace(sql):
            nonlocal lookups
            if sql.startswith("SELECT hash FROM manifest WHERE"):
                lookups += 1

        def traced(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(trace)
            return db

        results = {}
        with patch.object(sqlite3, "connect", traced):
            for mode in ("forced", "transitions"):
                timings = []
                lookups = 0
                for _ in range(repeats):
                    start = time.perf_counter()
                    with Vault().open() as v:
                        if mode == "forced":
                            v.sync(set(v._cache.timed), cached=True)
                    timings.append((time.perf_counter() - start) * 1000)
                results[mode] = dict(median_ms=statistics.median(timings), lookups=lookups)
        return dict(size=size, repeats=repeats, results=results)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
