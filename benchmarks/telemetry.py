"""Measure local bridge overhead on synthetic host payloads; no real sessions."""
import json
import os
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter_ns

from vec2context import call, telemetry


def measure(fn, n=300):
    times = []
    for _ in range(n):
        start = perf_counter_ns()
        fn()
        times.append((perf_counter_ns() - start) / 1e6)
    return {"p50_ms": median(times), "p95_ms": sorted(times)[int(n * .95) - 1], "n": n}


def main():
    with tempfile.TemporaryDirectory() as root:
        root = Path(root)
        os.environ.update(VEC_HOME=str(root / "vault"), VEC_PROJECT="synthetic-telemetry")
        os.environ.pop("VEC_E5_DIR", None)
        os.environ.pop("VEC_TELEMETRY_FILE", None)
        os.environ.pop("VEC_TELEMETRY_SESSION", None)
        # Fast-path comparison: no vault, no vector engine, no external services.
        payload = {"query": "sqlite", "budget": 0}
        baseline = measure(lambda: call("memory_search", payload))
        file = root / "usage.json"
        os.environ.update(VEC_TELEMETRY_FILE=str(file), VEC_TELEMETRY_SESSION="synthetic")
        sample = telemetry.Sample(1000000, 1000)
        publish = measure(lambda: telemetry.publish(file, "synthetic", sample), n=100)
        read = measure(lambda: telemetry.read(file, "synthetic"))
        managed = measure(lambda: call("memory_search", payload))
        telemetry.publish(file, "synthetic", telemetry.Sample(1000000, 1000000))
        stopped = measure(lambda: call("memory_search", {"query": "sqlite"}))
        print(json.dumps(dict(baseline_budget_zero=baseline, managed_budget_zero=managed,
                              read=read, publish=publish, stopped_full=stopped), indent=2))


if __name__ == "__main__":
    main()
