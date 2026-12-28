"""Check both cutoff policies against fixed retrieval controls without timing."""

from contextlib import closing
from functools import partial
import json
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

from benchmarks.ablation import fixtures, measure, variant
from vec2context.retrieval import Index


def evaluate(assets):
    result = {}
    names = [
        "full",
        "adaptive",
        "broad",
        "dedup",
        "cutoff",
        "vectors",
        "weights",
        "adaptive+weights",
        "adaptive+dedup",
        "adaptive+vectors",
    ]
    for backend in ("hash", "e5"):
        if backend == "e5":
            os.environ["VEC_E5_DIR"] = str(assets)
        output = result[backend] = {}
        for name, docs, cases in fixtures(assets / "oracle.json"):
            print(backend, name, file=sys.stderr)
            group = output[name] = {}
            with closing(sqlite3.connect(":memory:")) as db:
                index = Index(db)
                index.put_many(docs.values())
                for budget in (320, 800):
                    rows = group[budget] = {}
                    for key in names:
                        method = (
                            variant(*key.split("+")) if key != "full" else variant()
                        )
                        payloads, metrics, _ = measure(
                            partial(method, budget=budget), index, cases
                        )
                        if any((len(r.encode()) + 2) // 3 > budget for r in payloads):
                            raise ValueError("Budget exceeded")
                        rows[key] = metrics
    return result


if __name__ == "__main__":
    with patch.dict(
        os.environ,
        {k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
        clear=True,
    ):
        print(json.dumps(evaluate(Path(sys.argv[1])), indent=2))
