"""Synthetic local Markdown scale test. Run each size in a fresh process."""

import argparse
import json
import os
import resource
import tempfile
import time
from math import ceil

from vec2context import call
from vec2context.store import Record, Vault


def measure(n, samples):
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(VEC_HOME=directory, VEC_PROJECT="synthetic-scale")
        v = Vault()
        for i in range(n):
            doc = Record(id=f"{i:032x}", project=v.project, user=v.user,
                         title=f"Module {i}", content=f"SQLite details for marker{i}",
                         version=1, source="fixture", evidence=["synthetic"],
                         created="2026", updated="2026")
            (v.root / (doc.id + ".md")).write_text(v.markdown(doc))
        start = time.perf_counter()
        assert call("memory_stats", {})["items"][0]["count"] == n
        cold = time.perf_counter() - start
        output = {}
        for tool in ("memory_stats", "memory_search"):
            times = []
            for i in range(samples):
                args = {"query": f"marker{i}", "limit": 1} if tool == "memory_search" else {}
                start = time.perf_counter()
                result = call(tool, args)
                times.append((time.perf_counter()-start)*1000)
                assert result["ok"]
                if args:
                    assert result["items"][0]["id"] == f"{i:032x}"
                else:
                    assert result["items"][0]["count"] == n
            output[tool] = {f"p{p}_ms": sorted(times)[ceil(p*samples/100)-1] for p in (50,95,99)}
        with v.open():
            plans = [row[-1] for row in v.db.execute(
                "EXPLAIN QUERY PLAN SELECT hash FROM manifest WHERE id=?", ("0"*32,))]
            plans.extend(row[-1] for row in v.db.execute(
                "EXPLAIN QUERY PLAN SELECT id,max(1-vec_distance_cosine(v,?)) AS sim "
                "FROM embeddings WHERE (? IS NULL OR level=?) GROUP BY id ORDER BY sim DESC,id LIMIT ?",
                (b"", 2, 2, 30)))
            watching = v._cache.watch is not None
        return dict(notes=n, samples=samples, cold_seconds=cold, watching=watching,
                    peak_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    cpu_seconds=time.process_time(), bytes=sum(p.stat().st_size for p in v.root.iterdir()),
                    plans=plans, **output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=int, default=1000)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.samples <= args.notes:
        parser.error("Require 1 <= samples <= notes")
    print(json.dumps(measure(args.notes, args.samples), indent=2))
