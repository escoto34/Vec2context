"""Compare complete retrieval outputs against an existing baseline checkout."""

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import sqlite3
from statistics import mean
import sys

from vec2context.retrieval import Index, tokens


def baseline_index(path):
    package = path.resolve() / "vec2context"
    spec = importlib.util.spec_from_file_location(
        "vec2context_baseline", package / "__init__.py",
        submodule_search_locations=[str(package)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return sys.modules["vec2context_baseline.retrieval"].Index


def compare(old_index):
    docs, cases = [], []
    for i, line in enumerate(
        Path(__file__).with_name("programming.tsv").read_text().splitlines()
    ):
        title, answer, body, query = line.split("\t")
        answer = answer.strip()
        key = f"{i:032x}"
        level = (
            1 if "Checkpoint" in title else 3 if "error" in title.lower()
            else 4 if "CLI" in title else 2
        )
        docs.append(dict(
            id=key, title=title, content=f"[{answer}] {body}", level=level,
            entities=[], tags=[], relations=[], validation="verified",
            confidence=0.9, importance=0.7,
        ))
        cases.append((query, key, answer))
    cases.extend((q, None, None) for q in (
        "capital de Turquía", "lunar tides", "Kafka partition count",
        "¿versión de Ruby?", "timeout SMTP",
    ))
    dbs = [sqlite3.connect(":memory:") for _ in range(2)]
    try:
        indexes = [old_index(dbs[0]), Index(dbs[1])]
        for index in indexes:
            index.put_many(docs)
        metrics, comparisons = {}, 0
        for mode in "BCDEF":
            results = []
            for query, expected, answer in cases:
                a, b = [i.search(query, mode=mode) for i in indexes]
                assert a == b, (mode, query, a, b)
                comparisons += 1
                results.append((a, expected, answer))
                for budget in (1, 16, 17, 40, 64, 100, 180, 300, 4096):
                    for level in (None, 1, 2, 3, 4):
                        a, b = [i.search(
                            query, mode=mode, budget=budget, limit=5, level=level,
                        ) for i in indexes]
                        assert a == b, (mode, query, budget, level, a, b)
                        comparisons += 1
            positions = [
                next((j for j, x in enumerate(items, 1) if x["id"] == expected), 0)
                for items, expected, _ in results if expected
            ]
            metrics[mode] = dict(
                recall=mean(bool(x) for x in positions),
                mrr=mean(1 / x if x else 0 for x in positions),
                ndcg=mean(1 / math.log2(x + 1) if x else 0 for x in positions),
                abstention=mean(not x for x, e, _ in results if not e),
                tokens=mean(tokens(json.dumps(x, ensure_ascii=False)) for x, _, _ in results),
                extract=mean(bool(x and x[0]["summary"].startswith("[" + a + "]"))
                             for x, e, a in results if e),
            )
        return dict(comparisons=comparisons, metrics_identical=metrics)
    finally:
        for db in dbs:
            db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    os.environ.pop("VEC_E5_DIR", None)
    print(json.dumps(compare(baseline_index(args.baseline)), indent=2))
