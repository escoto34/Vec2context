"""Run the retrieval comparison with public or synthetic data only."""

from contextlib import closing
import json
import math
import os
from pathlib import Path
import re
import resource
import sqlite3
from statistics import mean, median
import sys
import tempfile
import time

from vec2context.retrieval import Index, tokens


def inputs(oracle=None):
    docs, cases = {}, []

    def add(title, content, level):
        key = f"{len(docs):032x}"
        docs[key] = dict(
            id=key,
            title=title,
            content=content,
            level=level,
            entities=[],
            tags=[],
            relations=[],
            validation="verified",
            confidence=0.9,
            importance=0.7,
        )
        return key

    if oracle is not None:
        ids = {}
        for row in json.loads(Path(oracle).read_text())[:25]:
            for key, session in zip(
                row["haystack_session_ids"], row["haystack_sessions"], strict=True
            ):
                if key not in ids:
                    ids[key] = add(
                        "Session", "\n".join(t["content"] for t in session), 3
                    )
            cases.append(
                (row["question"], {ids[k] for k in row["answer_session_ids"]}, None)
            )
    else:
        for line in (
            Path(__file__).with_name("programming.tsv").read_text().splitlines()
        ):
            title, answer, body, q = line.split("\t")
            level = (
                1
                if "Checkpoint" in title
                else 3
                if "error" in title.lower()
                else 4
                if "CLI" in title
                else 2
            )
            key = add(title, f"[{answer.strip()}] {body}", level)
            cases.append((q, {key}, answer.strip()))
        cases.extend(
            (q, set(), None)
            for q in (
                "capital de Turquía",
                "lunar tides",
                "Kafka partition count",
                "¿versión de Ruby?",
                "timeout SMTP",
            )
        )
    return docs, cases


def score(items, expected):
    ids = [i["id"] for i in items[:10]]
    positions = [pos for pos, k in enumerate(ids, 1) if k in expected]
    ideal = sum(1 / math.log2(pos + 1) for pos in range(1, min(10, len(expected)) + 1))
    return dict(
        recall=len(positions) / len(expected),
        precision=len(positions) / 10,
        mrr=1 / positions[0] if positions else 0,
        ndcg=sum(1 / math.log2(pos + 1) for pos in positions) / ideal,
    )


def evaluate(mode, index, cases):
    measures, abstentions, extract, latency, costs = [], [], [], [], []
    for _ in range(3):
        for query, expected, answer in cases:
            start = time.perf_counter()
            if mode == "A":
                items = [
                    dict(id=k, title=t, level=tier, summary=b)
                    for k, t, tier, b in index.db.execute(
                        "SELECT id,title,level,content FROM cards JOIN passages ON cards.rowid=passages.rowid ORDER BY id"
                    )
                ]
            else:
                items = index.search(query, mode=mode)
            costs.append(tokens(json.dumps(items, ensure_ascii=False)))
            latency.append(1e3 * (time.perf_counter() - start))
            if expected:
                measures.append(score(items, expected))
            else:
                abstentions.append(not items)
            if answer:
                match = items and re.match(r"\[(.*?)\]", items[0]["summary"])
                extract.append(bool(match and match[1] == answer))
    return dict(
        **{k: mean(x[k] for x in measures) for k in measures[0]},
        tokens=mean(costs),
        abstain=mean(abstentions) if abstentions else None,
        extract=mean(extract) if extract else None,
        p50_ms=median(latency),
        p95_ms=sorted(latency)[math.ceil(0.95 * len(latency)) - 1],
    )


def bench(path, oracle=None):
    docs, cases = inputs(oracle)
    start = time.perf_counter()
    with closing(sqlite3.connect(path)) as db, db:
        i = Index(db)
        i.put_many(docs.values())
    result = dict(
        docs=len(docs),
        queries=len(cases),
        backend="E5" if os.getenv("VEC_E5_DIR") else "hash",
        index_ms=1e3 * (time.perf_counter() - start),
        index_bytes=path.stat().st_size,
    )
    with closing(sqlite3.connect(path)) as db:
        i = Index(db)
        for mode in "ABCDEF":
            result[mode] = evaluate(mode, i, cases)
            result[mode]["savings"] = 1 - result[mode]["tokens"] / result["A"]["tokens"]
    result["peak_MiB"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    return result


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        oracle = sys.argv[1] if len(sys.argv) > 1 else None
        print(json.dumps(bench(Path(tmp) / "index.sqlite", oracle), indent=2))
