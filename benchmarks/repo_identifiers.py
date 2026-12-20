"""Probe real Python definitions using generated literal and split queries."""
import ast
from collections import Counter
from contextlib import closing
from itertools import product
import json
import os
import re
import sqlite3
from statistics import mean
import subprocess
from unittest.mock import patch

from vec2context.retrieval import Index

REVISION = "892219703570978df4e73e6c8d9f0ed4bc864ec5a80cff2110361612be9ef1c0"


def definitions():
    paths = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", REVISION,
                                     "vec2context"], text=True).splitlines()
    for path in paths:
        if not path.endswith(".py"):
            continue
        source = subprocess.check_output(["git", "show", REVISION + ":" + path], text=True)
        lines = source.splitlines()
        for node in ast.parse(source).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                yield path, node.name, "\n".join(lines[node.lineno-1:node.end_lineno])[:1500]


def run():
    notes = list(definitions())
    counts = Counter(name for _, name, _ in notes)
    queries = {"literal": [], "snake": [], "mixed": []}
    for i, (_, name, _) in enumerate(notes):
        if counts[name] != 1:
            continue
        queries["literal"].append((i, name))
        parts = re.findall(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[0-9]+", name)
        if len(parts) > 1:
            queries["snake" if "_" in name.strip("_") else "mixed"].append((i, " ".join(parts).lower()))
    arms = []
    for code, mmr in product("01", repeat=2):
        with patch.dict(os.environ, VEC_CODE_TERMS=code, VEC_MMR=mmr, VEC_E5_DIR=""), closing(
            sqlite3.connect(":memory:")
        ) as db:
            idx = Index(db)
            idx.put_many([dict(id=f"{i:032x}", title=path, content=body, level=2, tags=[], entities=[],
                               confidence=.9, importance=.6, relations=[], validation="verified")
                          for i, (path, _, body) in enumerate(notes)])
            arm = dict(code=code, mmr=mmr)
            for group, samples in queries.items():
                ranks = []
                for i, query in samples:
                    ids = [r["id"] for r in idx.search(query, mode="F", limit=5)]
                    expected = f"{i:032x}"
                    ranks.append(1/(1+ids.index(expected)) if expected in ids else 0)
                arm[group] = dict(n=len(ranks), first=ranks.count(1), found=sum(bool(r) for r in ranks),
                                  mrr=mean(ranks))
            arms.append(arm)
    return dict(revision=REVISION, definitions=len(notes), arms=arms)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
