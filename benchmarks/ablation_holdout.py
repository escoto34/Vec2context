"""Quality only. Pool the remaining LongMemEval oracle rows in groups of 25."""

from contextlib import closing
from functools import lru_cache, partial
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks.ablation import measure, variant
from benchmarks import run, fetch
from vec2context import retrieval


def evaluate(path, budget):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != fetch.FILES["oracle"][0][2]:
        raise ValueError("Expected the pinned LongMemEval oracle file")
    rows = json.loads(raw)[25:]
    methods = {
        "full": variant(),
        **{
            n: variant(*n.split("+"))
            for n in (
                "adaptive",
                "broad",
                "adaptive+dedup",
                "adaptive+weights",
                "adaptive+vectors",
                "vectors",
                "cutoff",
                "dedup",
                "lexical",
                "similarity",
                "cap",
                "cutoff+dedup",
                "vectors+dedup",
                "vectors+cutoff",
            )
        },
    }
    results = {n: [] for n in methods}
    with TemporaryDirectory() as tmp:
        part = Path(tmp) / "part.json"
        for i in range(0, len(rows), 25):
            part.write_text(json.dumps(rows[i : i + 25]))
            docs, cases = run.inputs(part)
            with closing(sqlite3.connect(":memory:")) as db:
                index = retrieval.Index(db)
                index.put_many(docs.values())
                for name, method in methods.items():
                    payloads, _, _ = measure(
                        partial(method, budget=budget), index, cases
                    )
                    for payload, (_, ids, _) in zip(payloads, cases, strict=True):
                        if retrieval.tokens(payload) > budget:
                            raise ValueError("Exceeded budget")
                        items = json.loads(payload)
                        results[name].append(
                            (
                                run.score(items, ids)["recall"],
                                int(bool(items and items[0]["id"] in ids)),
                                retrieval.tokens(payload),
                            )
                        )
    return {
        name: dict(
            queries=len(values),
            recall=round(mean(x[0] for x in values), 5),
            top1=sum(x[1] for x in values),
            tokens=round(mean(x[2] for x in values), 2),
            wins=sum(x[0] > y[0] for x, y in zip(values, results["full"], strict=True)),
            losses=sum(
                x[0] < y[0] for x, y in zip(values, results["full"], strict=True)
            ),
        )
        for name, values in results.items()
    }


if __name__ == "__main__":
    # Reuse deterministic term lists across variants. No timings in this pass.
    with (
        patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
            clear=True,
        ),
        patch.object(retrieval, "terms", lru_cache(maxsize=256)(retrieval.terms)),
    ):
        print(
            json.dumps(
                {b: evaluate(Path(sys.argv[1]), b) for b in (320, 800)}, indent=2
            )
        )
