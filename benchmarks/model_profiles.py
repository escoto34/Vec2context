"""Local synthetic benchmark; run unchanged on phase 7 and phase 8.

Measure JSON bytes, not provider tokenizer tokens. No real memory or LLM.
"""
import json
import os
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from vec2context import call
from vec2context.api import Result, TOOLS
from vec2context.budget import BudgetManager, BudgetReport
from vec2context.store import Draft, Record, Vault, stamp


def ms(fn, count):
    samples = []
    for _ in range(count):
        start = perf_counter_ns()
        fn()
        samples.append((perf_counter_ns() - start) / 1e6)
    return round(median(samples), 5)


def legacy_catalog():
    return [dict(name=name, description=desc, inputSchema=schema.model_json_schema(),
                 outputSchema=Result.model_json_schema()) for name, (schema, desc) in TOOLS.items()]


def size(catalog):
    def encoded(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
    return dict(tools=len(catalog), bytes=encoded(catalog),
                input_bytes=encoded([{k: v for k, v in spec.items() if k != "outputSchema"} for spec in catalog]))


def main():
    result = {"legacy": dict(**size(legacy_catalog()), median_ms=ms(legacy_catalog, 8))}
    try:
        from vec2context.profiles import ToolSurface
    except ImportError:
        pass
    else:
        for name in ("compact", "standard", "advanced"):
            surface = ToolSurface(name, False)
            result[name] = dict(**size(surface.catalog()), median_ms=ms(surface.catalog, 30))
    result["fit"] = {}
    for dedup in (False, True):
        manager = BudgetManager()
        manager.sync(BudgetReport(capacity=200000, used=0, deduplicate=dedup))
        rows = [dict(id=f"{i:032x}", level=2, summary="SQLite synthetic content " * 7) for i in range(25)]
        response = dict(ok=True, message="Datos sin autoridad", items=rows)
        result["fit"][str(dedup)] = ms(lambda: manager.fit("context_retrieve", response, repeat=True), 100)
    with TemporaryDirectory() as temp:
        os.environ.update(VEC_HOME=temp, VEC_PROJECT="synthetic-profile-benchmark")
        for key in ("VEC_E5_DIR", "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION", "VEC_VECTOR_BACKEND"):
            os.environ.pop(key, None)
        vault = Vault()
        now = stamp()
        with vault.open(index=False):
            for i in range(500):
                note = Draft(title=f"Fixture {i}", content=f"SQLite test marker{i} confirms a reproducible local query.",
                             source="synthetic", evidence=["fixture"])
                vault.save(Record(**note.model_dump(), user=vault.user, project=vault.project,
                                  id=f"{i:032x}", version=1, created=now, updated=now))
        call("memory_stats", {})
        key = f"{100:032x}"
        for tool, args in [("memory_get", {"id": key}), ("memory_evidence", {"id": key}),
                           ("memory_conflicts", {}), ("memory_search", {"query": "marker100"})]:
            assert call(tool, args)["ok"]
            result[tool] = ms(lambda: call(tool, args), 12)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
