"""Paired search ablations. Only synthetic fixtures and the public oracle subset."""

from contextlib import closing
import inspect
import json
import math
import os
from pathlib import Path
import platform
import random
import sqlite3
from statistics import mean, median
import sys
from textwrap import dedent
from time import perf_counter_ns
from unittest.mock import patch

from benchmarks import policy_transfer, run
from vec2context import retrieval

# Compile isolated copies so experimental branches never enter the runtime.
EDITS = {
    "adaptive": ('os.getenv("VEC_ADAPTIVE_CUTOFF") == "1"', "True"),
    "broad": ("and _supported(cards[key], words)", ""),
    "vectors": ('if mode != "B" and', "if False and"),
    "lexical": ('if mode != "C":', "if False:"),
    "weights": ('if mode in ("E", "F"):', "if False:"),
    "cutoff": ("if ranks[key] >= 0.55 * ranks[best]", "if True"),
    "cap": ("order = order[: min(limit, 2 + len(words))]", "pass"),
    "links": ("json.loads(cards[best][6])[:2]", "()"),
    "dedup": ('if mode == "F" and results', "if False"),
    "similarity": ("if sim >= (threshold if self.directory else 0.22):", "if True:"),
    "snippets": (
        'summary = " ".join(body[offset : offset + 180].split())',
        'summary = " ".join(body[:180].split())',
    ),
    "accent": ("if not match and not body.isascii():", "if False:"),
    "window_rescue": ("or (key in lexical and key in segmented)", ""),
}


def variant(*removed):
    if not removed:
        return retrieval.Index.search
    source = dedent(inspect.getsource(retrieval.Index.search))
    if "broad" in removed and "adaptive" not in removed:
        removed = ("adaptive", *removed)
    for name in removed:
        old, new = EDITS[name]
        if source.count(old) != (2 if name == "dedup" else 1):
            raise RuntimeError(f"Review search changes before removing {name}")
        source = source.replace(old, new)
    namespace = vars(retrieval).copy()
    exec(compile(source, "<ablation>", "exec"), namespace)
    return namespace["search"]


def fixtures(oracle):
    docs, cases = run.inputs()
    yield "programming", docs, cases
    template = next(iter(docs.values()))
    transfer = {
        str(i): dict(template, id=str(i), title=t, content=b)
        for i, (t, b) in enumerate(policy_transfer.NOTES)
    }
    yield (
        "transfer",
        transfer,
        [
            (q, {str(k)} if k is not None else set(), None)
            for q, k in policy_transfer.CASES
        ],
    )
    large = docs.copy()
    for i in range(1000):
        key = f"{1000 + i:032x}"
        word = ("backend", "proxy", "catalog", "database", "test")[i % 5]
        large[key] = dict(
            template,
            id=key,
            title=f"Archive {i}",
            content=f"Historical {word} incident in module{i} region{i % 43}.",
        )
    yield "archive", large, cases
    linked, queries = {}, []
    for i in range(20):
        a, b, c = (f"{3 * i + j:032x}" for j in range(3))
        body = "Old logs. " * 40 + f"réplica{i} [region{i}]"
        linked[a] = dict(template, id=a, title="Routing", content=body, relations=[c])
        linked[b] = dict(linked[a], id=b, relations=[])
        linked[c] = dict(template, id=c, title="Fallback", content=f"backup{i}")
        queries.append((f"replica{i}", {a, c}, f"region{i}"))
    yield "linked", linked, queries
    if oracle:
        yield "oracle", *run.inputs(oracle)


def measure(search, index, cases):
    elapsed, hits, first, costs, empty, visible, recalls, outputs = (
        [],
        [],
        [],
        [],
        [],
        [],
        [],
        [],
    )
    for q, expected, answer in cases:
        start = perf_counter_ns()
        rows = search(index, q)
        payload = json.dumps(rows, ensure_ascii=False)
        elapsed.append((perf_counter_ns() - start) / 1e6)
        ids = [r["id"] for r in rows]
        cost = retrieval.tokens(payload)
        if len(ids) != len(set(ids)) or len(ids) > 10 or cost > 800:
            raise ValueError("Invalid result")
        costs.append(cost)
        outputs.append(payload)
        if expected:
            hits.append(bool(expected.intersection(ids)))
            recalls.append(len(expected.intersection(ids)) / len(expected))
            first.append(bool(ids and ids[0] in expected))
        else:
            empty.append(not ids)
        if answer:
            visible.append(
                any(r["id"] in expected and f"[{answer}]" in r["summary"] for r in rows)
            )
    return (
        outputs,
        dict(
            hits=sum(hits),
            top1=sum(first),
            recall=round(mean(recalls), 5),
            abstain=sum(empty),
            visible=sum(visible) if visible else None,
            tokens=round(mean(costs), 2),
        ),
        (
            round(median(elapsed), 4),
            round(sorted(elapsed)[math.ceil(0.95 * len(cases)) - 1], 4),
        ),
    )


def compare(index, cases):
    names = [
        "full",
        *EDITS,
        "vectors+cutoff",
        "cutoff+cap",
        "weights+cutoff",
        "adaptive+dedup",
        "adaptive+weights",
        "adaptive+vectors",
    ]
    if not index.directory:
        names.remove("window_rescue")
    methods = {n: variant(*n.split("+")) if n != "full" else variant() for n in names}
    expected, report = {}, {}
    for name, method in methods.items():
        rows, quality, _ = measure(method, index, cases)
        expected[name] = rows
        report[name] = dict(
            **quality,
            p50_ms=[],
            p95_ms=[],
            changed=sum(a != b for a, b in zip(expected["full"], rows, strict=True)),
        )
    rng = random.Random(34)
    for _ in range(7):
        rng.shuffle(names)
        for n in names:
            rows, _, (p50, p95) = measure(methods[n], index, cases)
            if rows != expected[n]:
                raise ValueError(f"Unstable output for {n}")
            report[n]["p50_ms"].append(p50)
            report[n]["p95_ms"].append(p95)
    return report


def profile_oracle(assets):
    import cProfile
    import pstats

    docs, cases = run.inputs(assets / "oracle.json")
    with closing(sqlite3.connect(":memory:")) as db:
        index = retrieval.Index(db)
        index.put_many(docs.values())
        for method in (variant(), variant("dedup")):
            profiler = cProfile.Profile()
            profiler.runcall(measure, method, index, cases)
            pstats.Stats(profiler).sort_stats("cumtime").print_stats(15)


def main(assets):
    result = dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version)
    for backend in ("hash", "e5"):
        if backend == "e5":
            if not assets:
                break
            os.environ["VEC_E5_DIR"] = str(assets)
        result[backend] = {}
        for name, docs, cases in fixtures(assets / "oracle.json" if assets else None):
            print(backend, name, file=sys.stderr)
            with closing(sqlite3.connect(":memory:")) as db:
                index = retrieval.Index(db)
                index.put_many(docs.values())
                result[backend][name] = dict(
                    notes=len(docs),
                    queries=len(cases),
                    positives=sum(bool(ids) for _, ids, _ in cases),
                    results=compare(index, cases),
                )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    with patch.dict(
        os.environ,
        {k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
        clear=True,
    ):
        if sys.argv[2:] == ["--profile"]:
            profile_oracle(Path(sys.argv[1]))
        else:
            main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
