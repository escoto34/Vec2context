"""Interleave a trusted reference checkout and this tree using synthetic data."""

from contextlib import closing
from functools import partial
import json
import os
from pathlib import Path
import random
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

from benchmarks.ablation import fixtures, measure
from vec2context import call, retrieval, relations
from vec2context.store import Record, Vault


def paired(reference, current, repeats=1):
    samples = {"reference": [], "current": []}
    arms = [("reference", reference), ("current", current)]
    expected = reference()
    for i in range(8):
        arms.reverse()
        for name, fn in arms:
            start = perf_counter_ns()
            for _ in range(repeats):
                result = fn()
            ms = (perf_counter_ns() - start) / (1e6 * repeats)
            if result != expected:
                raise ValueError(f"Result drift in {name} batch {i}")
            if i:
                samples[name].append(round(ms, 4))
    return samples


def graph(expand):
    docs = {
        str(i): SimpleNamespace(
            title="Café",
            content="réplica 数据 " * 16,
            relations=[str(j) for j in range(i + 1, i + 17)],
            status="active",
            valid_from=None,
            valid_until=None,
            level=2,
            version=1,
            confidence=0.9,
            validation="verified",
        )
        for i in range(48)
    }
    return lambda: expand(docs, [{"id": "0"}], depth=3, limit=25, budget=4096)


def api_batch(method, cases):
    def run():
        output = []
        for q, _, _ in cases:
            result = method("memory_search", {"query": q})
            if not result["ok"]:
                raise ValueError("API failure")
            output.append(result["items"])
        return output

    return run


def main(oracle):
    import reference_vec
    from reference_vec import retrieval as old, relations as old_graph

    results = {"graph": paired(graph(old_graph.expand), graph(relations.expand), 100)}
    rng = random.Random(31)
    texts = [
        "".join(rng.choices("Az \n_ßéñİ中文🙂\u0301ﬃΣ", k=128)) for _ in range(500)
    ]
    if any(old.terms(t) != retrieval.terms(t) for t in texts):
        raise ValueError("Term normalization drift")
    for label, phrase in {
        "ascii": "Example text with sample words ",
        "spanish": "Café, árbol, niño, canción y acción. ",
        "cjk": "漢字の文字列テストです。",
        "mixed": "aäbëçＡx人",
    }.items():
        data = phrase * 150
        results["terms_" + label] = paired(
            partial(old.terms, data), partial(retrieval.terms, data), 50
        )
    for name, docs, cases in fixtures(oracle):
        if name == "archive":
            rng = random.Random(57)
            for d in docs.values():
                d.update(confidence=rng.uniform(0.5, 1), importance=rng.random())
        with closing(sqlite3.connect(":memory:")) as db:
            a, b = old.Index(db), retrieval.Index(db)
            a.put_many(docs.values())

            def batch(index):
                return lambda: [
                    index.search(q, budget=budget)
                    for q, _, _ in cases
                    for budget in (320, 800)
                ]

            results[name] = paired(batch(a), batch(b))
            if name == "archive":
                for budget in (320, 800):
                    for flag in ("0", "1"):
                        with patch.dict(os.environ, VEC_ADAPTIVE_CUTOFF=flag):
                            results[f"mixed_{budget}_{flag}"] = measure(
                                partial(retrieval.Index.search, budget=budget), b, cases
                            )[1]
        if name not in ("programming", "archive"):
            continue
        with (
            TemporaryDirectory() as home,
            patch.dict(os.environ, VEC_HOME=home, VEC_PROJECT="synthetic-paired"),
        ):
            v = Vault()
            for data in docs.values():
                d = Record(
                    **data,
                    project=v.project,
                    user=v.user,
                    version=1,
                    source="fixture",
                    evidence=["synthetic"],
                    created="2026",
                    updated="2026",
                )
                (v.root / (d.id + ".md")).write_text(v.markdown(d))
            if call("memory_stats", {})["items"][0]["count"] != len(docs):
                raise ValueError("Missing notes")
            results["api_" + name] = paired(
                api_batch(reference_vec.call, cases), api_batch(call, cases)
            )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    with patch.dict(
        os.environ,
        {k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
        clear=True,
    ):
        main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
