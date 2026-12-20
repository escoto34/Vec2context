"""Measure both per-read savings and the cost of scanning many counter files."""
import json
import os
from statistics import median
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from benchmarks.history import measure
from vec2context.store import Record, Vault


def scan(count=500, samples=15):
    with TemporaryDirectory() as tmp, patch.dict(
        os.environ, VEC_HOME=tmp, VEC_PROJECT="usage-scale",
        VEC_TRACK_USAGE="sidecar", VEC_FS_EVENTS="0", VEC_RECORD_CACHE="1"
    ):
        result = {}
        with Vault().open(index=False) as v:
            for i in range(count):
                v.save(Record(id=f"{i:032x}", user=v.user, project=v.project,
                              title="Fixture", content=f"Project marker number {i}.",
                              source="synthetic", evidence=["test"], version=1,
                              created="2026", updated="2026"))
        for active in (False, True):
            with Vault().open(index=False) as v:
                if active:
                    for row in list(v._records()):
                        v.track_read(row)
            timings = []
            for i in range(samples + 1):
                start = time.perf_counter_ns()
                with Vault().open(index=False) as v:
                    assert len(v.docs) == count
                timings.append((time.perf_counter_ns()-start)/1e6)
            result["all" if active else "none"] = median(timings[1:])
        return dict(notes=count, samples=samples, median_ms=result)


def run():
    rows = []
    modes = (True, False, "sidecar")
    with patch.dict(os.environ, VEC_FS_EVENTS="0", VEC_RECORD_CACHE="1"):
        for i in range(5):
            for distinct in (False, True):
                for mode in (modes if i % 2 == 0 else modes[::-1]):
                    rows.append(measure(250, distinct, mode))
    return {"history": rows, "scan": scan()}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
