"""Verify search trade-offs through the public Python API on synthetic Markdown."""

from contextlib import nullcontext
import cProfile
import json
import os
import random
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks.ablation import fixtures, measure, variant
from vec2context import call
from vec2context.retrieval import Index
from vec2context.store import Record, Vault


def query(_, text):
    result = call("memory_search", {"query": text})
    if not result["ok"]:
        raise RuntimeError(result["message"])
    return result["items"]


def evaluate(docs, cases, profile):
    vault = Vault()
    for data in docs.values():
        doc = Record(
            **data,
            project=vault.project,
            user=vault.user,
            version=1,
            source="fixture",
            evidence=["synthetic"],
            created="2026",
            updated="2026",
        )
        (vault.root / (doc.id + ".md")).write_text(vault.markdown(doc))
    if call("memory_stats", {})["items"][0]["count"] != len(docs):
        raise ValueError("Incomplete vault")
    if profile:
        cProfile.runctx(
            "measure(query, None, cases)", globals(), locals(), sort="cumtime"
        )
        return
    names = ["full", "vectors", "cutoff", "dedup", "lexical", "weights", "record_cache"]
    methods = {n: variant(n) for n in names if n not in ("full", "record_cache")}
    rng = random.Random(34)
    expected, report = {}, {}
    for i in range(8):
        if i:
            rng.shuffle(names)
        for n in names:
            os.environ["VEC_RECORD_CACHE"] = "0" if n == "record_cache" else "1"
            query(None, cases[0][0])
            with (
                patch.object(Index, "search", methods[n])
                if n not in ("full", "record_cache")
                else nullcontext()
            ):
                rows, quality, (p50, p95) = measure(query, None, cases)
            if not i:
                expected[n] = rows
                report[n] = dict(**quality, p50_ms=[], p95_ms=[])
            elif expected[n] != rows:
                raise ValueError(f"Unstable API results for {n}")
            else:
                report[n]["p50_ms"].append(p50)
                report[n]["p95_ms"].append(p95)
    return report


if __name__ == "__main__":
    output = {}
    for name, docs, cases in fixtures(None):
        if "--long" in sys.argv:
            if name != "programming":
                continue
            name = "long"
            docs = {
                k: dict(d, content=d["content"] + (f" trace{k[-3:]}" * 500))
                for k, d in docs.items()
            }
        elif name not in ("programming", "archive"):
            continue
        with (
            TemporaryDirectory() as home,
            patch.dict(
                os.environ,
                {
                    **{k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
                    "VEC_HOME": home,
                    "VEC_PROJECT": "ablation",
                },
                clear=True,
            ),
        ):
            output[name] = evaluate(docs, cases, "--profile" in sys.argv)
    print(json.dumps(output, indent=2))
