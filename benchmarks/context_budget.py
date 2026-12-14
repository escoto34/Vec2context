"""Synthetic, same-process context accounting experiment (not LLM token usage)."""

import json
import os
import tempfile
from time import perf_counter

from vec2context import call
from vec2context.budget import cost
from vec2context.retrieval import tokens


def run():
    results = {}
    previous = {key: os.environ.get(key) for key in ("VEC_HOME", "VEC_PROJECT", "VEC_E5_DIR")}
    try:
        os.environ.pop("VEC_E5_DIR", None)
        with tempfile.TemporaryDirectory() as root:
            os.environ["VEC_HOME"] = root
            for name, used, dedup in [("legacy", None, False), ("normal", 0, False),
                                      ("deduplicated", 0, True), ("near_full", 90000, False),
                                      ("full", 100000, False)]:
                os.environ["VEC_PROJECT"] = name
                for i in range(20):
                    response = call("memory_store", dict(title=f"SQLite component {i}",
                        content=f"SQLite component {i} uses WAL, recovery and integrity checks.",
                        source="synthetic", evidence=["fixture"]))
                    if not response["ok"]:
                        raise RuntimeError(response["message"])
                if used is not None:
                    call("context_budget_sync", dict(capacity=100000, used=used,
                        reserve=4096, deduplicate=dedup))
                start = perf_counter()
                rows = [call("context_retrieve", {"query": "SQLite WAL", "budget": 800})
                        for _ in range(100)]
                elapsed = (perf_counter() - start) * 1000
                results[name] = dict(calls=len(rows), nonempty=sum(bool(r["items"]) for r in rows),
                    cards=sum(len(r["items"]) for r in rows),
                    estimated_item_tokens=sum(tokens(json.dumps(r["items"], ensure_ascii=False)) for r in rows),
                    estimated_accounting_units=sum(cost(r) for r in rows), elapsed_ms=elapsed)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
