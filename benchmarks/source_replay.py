"""Replay growing symbol inventories from installed distributions. No model pulls."""

import argparse
import ast
from collections import Counter
from contextlib import closing
from importlib.metadata import distribution
import json
import os
import random
import re
import sqlite3
from time import perf_counter
from unittest.mock import patch

from benchmarks.adaptive_eval import ollama_chat
from vec2context.retrieval import Index, tokens

PACKAGES = ("click", "httpx", "mcp")


def inventory(package):
    dist = distribution(package)
    pairs = []
    for file in sorted(dist.files or (), key=str):
        if file.parts[0] != package or file.suffix != ".py":
            continue
        for node in ast.parse(file.read_text(encoding="utf8")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                pairs.append((node.name, str(file)))
    counts = Counter(name for name, _ in pairs)
    return [(name, path) for name, path in pairs if counts[name] == 1]


def cards(notes, start, end):
    return [
        dict(
            id=f"{i:032x}",
            title=path,
            content=name,
            level=2,
            tags=[],
            entities=[],
            confidence=0.9,
            importance=0.6,
            relations=[],
            validation="verified",
        )
        for i, (name, path) in enumerate(notes[start:end], start)
    ]


def transfer():
    for package in (*PACKAGES, "pydantic"):
        notes = inventory(package)
        exact = {name: i for i, (name, _) in enumerate(notes)}
        for code in ("0", "1", "exact_then_split"):
            with (
                patch.dict(
                    os.environ,
                    VEC_CODE_TERMS="0" if code == "0" else "1",
                    VEC_MMR="0",
                    VEC_E5_DIR="",
                ),
                closing(sqlite3.connect(":memory:")) as db,
            ):
                idx = Index(db)
                idx.put_many(cards(notes, 0, len(notes)))
                for mode in ("B", "F"):
                    ranks = {"literal": [], "split": []}
                    for i, (name, _) in enumerate(notes):
                        parts = re.findall(
                            r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[0-9]+", name
                        )
                        queries = {"literal": name}
                        if len(parts) > 1:
                            queries["split"] = " ".join(parts).lower()
                        for key, query in queries.items():
                            if code == "exact_then_split" and query in exact:
                                ranks[key].append(int(exact[query] == i))
                                continue
                            ids = [
                                int(r["id"], 16)
                                for r in idx.search(query, mode=mode, limit=5)
                            ]
                            ranks[key].append(ids.index(i) + 1 if i in ids else 0)
                    for key, values in ranks.items():
                        yield dict(
                            package=package,
                            version=distribution(package).version,
                            code=code,
                            mode=mode,
                            query=key,
                            n=len(values),
                            first=values.count(1),
                            found=sum(map(bool, values)),
                            mrr=sum(1 / v for v in values if v) / len(values),
                        )


def cases(package, seed):
    notes = inventory(package)
    rng = random.Random(seed)
    rng.shuffle(notes)
    with (
        patch.dict(os.environ, VEC_CODE_TERMS="0", VEC_MMR="0", VEC_E5_DIR=""),
        closing(sqlite3.connect(":memory:")) as db,
    ):
        idx = Index(db)
        start = 0
        for end in (len(notes) // 2, len(notes)):
            idx.put_many(cards(notes, start, end))
            start = end
            target = rng.randrange(end - 8)
            symbol, expected = notes[target]
            question = f"Which file defines {symbol}? Return only its package-relative path including {package}/. If unknown return ?."
            hits = [int(row["id"], 16) for row in idx.search(symbol, mode="F", limit=8)]
            arms = {"empty": [], "recent": list(range(end - 8, end)), "F": hits}
            for arm in rng.sample(list(arms), len(arms)):
                ids = arms[arm]
                history = "".join(f"{notes[i][0]} {notes[i][1]}\n" for i in ids)
                yield (
                    dict(
                        package=package,
                        seed=seed,
                        size=end,
                        arm=arm,
                        rank=ids.index(target) + 1 if target in ids else 0,
                    ),
                    history + question,
                    expected,
                )


def run(model, chat=ollama_chat):
    for seed in (17, 83):
        for package in PACKAGES:
            for row, prompt, expected in cases(package, seed):
                start = perf_counter()
                reply = chat(
                    model, [dict(role="user", content=prompt)], seed=seed, max_tokens=40
                )
                yield dict(
                    **row,
                    model=model,
                    version=distribution(package).version,
                    ms=round((perf_counter() - start) * 1000),
                    estimate=tokens(prompt),
                    input=reply["input_tokens"],
                    output=reply["output_tokens"],
                    stop=reply["done_reason"],
                    correct=reply["message"]["content"].strip() == expected,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", nargs="?")
    model = parser.parse_args().model
    for result in run(model) if model else transfer():
        print(json.dumps(result), flush=True)
