"""Deterministic evaluation of Progressive Retrieval vs single-shot Core and Lab.

Measures Recall, Both-Facts Coverage, Precision, Pinned-L0 Retention,
Abstention on unanswerable queries, Rounds, Latency p50/p95, and Tokens.
"""

import json
import math
from pathlib import Path
from statistics import mean, median
import tempfile
import time

from benchmarks.coding_lab import build, fixture_scope
from vec2context import safe
from vec2context.preventive import plan_recall
from vec2context.progressive import progressive_retrieve
from vec2context.retrieval import tokens
from vec2context.store import Record, Vault, dump, stamp


NEGATIVE_QUERIES = [
    "capital of Turkey",
    "lunar tide schedule in Tokyo",
    "Kafka partition count for payments",
    "Ruby interpreter version",
    "SMTP handshake timeout",
    "PostgreSQL vacuum freeze age",
    "Kubernetes ingress TLS certificate",
    "Redis sentinel quorum",
    "GraphQL introspection policy",
    "gRPC keepalive interval",
]


def _p95(values: list[float]) -> float:
    s = sorted(values)
    return s[math.ceil(0.95 * len(s)) - 1]


def run() -> dict:
    cases, fixtures, _ = build()
    arms = ("core_single", "lab_single", "progressive")
    metrics: dict[str, list[dict]] = {arm: [] for arm in arms}
    abstentions: dict[str, list[bool]] = {arm: [] for arm in arms}
    l0_retained: dict[str, list[bool]] = {arm: [] for arm in arms}

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for idx, case in enumerate(cases):
            fixture = fixtures[case["id"]]
            for arm in arms:
                settings = {
                    "VEC_CONTEXT_POLICY": "lab" if arm == "lab_single" else "core",
                    "VEC_EVIDENCE_POLICY": "warn",
                    "VEC_RELATION_DEPTH": "2" if arm == "lab_single" else "0",
                    "VEC_PREVENTIVE_RECALL": "conservative",
                    "VEC_INTENT_FOCUS": "1",
                    "VEC_ADAPTIVE_CONTEXT": "selective" if arm == "progressive" else "off",
                }
                with fixture_scope(root, f"{case['id']}-{arm}", fixture, settings) as ids:
                    # Inject one critical L0 rule on every 5th case to test L0 preservation.
                    l0_id = None
                    if idx % 5 == 0:
                        with Vault().open(index=False) as v:
                            l0_id = f"{idx:032x}"
                            now = stamp()
                            v.save(
                                Record(
                                    id=l0_id,
                                    user=v.user,
                                    project=v.project,
                                    title="Critical safety invariant",
                                    content="Never bypass input validation or negative-bound checks.",
                                    source="policy/security.md",
                                    evidence=["Reviewed invariant"],
                                    validation="user",
                                    level=0,
                                    created=now,
                                    updated=now,
                                    version=1,
                                )
                            )

                    prompt = case["prompt"].split("\n")[0]
                    plan = plan_recall(prompt, mode="conservative", profile="compact")
                    q = plan.query if plan else prompt
                    t0 = time.perf_counter_ns()
                    rounds = 1
                    if arm == "progressive":
                        res, trace = progressive_retrieve(
                            case["prompt"],
                            q,
                            safe,
                            budget=320,
                            max_budget=960,
                            limit=3,
                            max_rounds=3,
                        )
                        rounds = trace.rounds
                    else:
                        res = safe("context_retrieve", {"query": q, "budget": 320, "limit": 3, "detail": "evidence"})
                    elapsed_ms = (time.perf_counter_ns() - t0) / 1e6

                    rows = res.get("items", []) if res.get("ok") else []
                    found = {r["id"] for r in rows if r.get("content") or r.get("summary")}
                    wanted = {ids["main"], ids["boundary"]}
                    metrics[arm].append(
                        {
                            "recall": len(found & wanted) / 2.0,
                            "both_facts": float(wanted <= found),
                            "precision": len(found & wanted) / max(1, len(found)),
                            "tokens": tokens(dump(rows)),
                            "ms": elapsed_ms,
                            "rounds": rounds,
                        }
                    )
                    if l0_id is not None:
                        l0_retained[arm].append(l0_id in found)

                    # Evaluate negative abstention on the first 10 fixtures.
                    if idx < len(NEGATIVE_QUERIES):
                        nq = NEGATIVE_QUERIES[idx]
                        if arm == "progressive":
                            nres, ntrace = progressive_retrieve(nq, nq, safe, budget=320, max_budget=640, limit=3)
                            abstentions[arm].append(bool(ntrace.abstained or not nres.get("items")))
                        else:
                            nres = safe("context_retrieve", {"query": nq, "budget": 320, "limit": 3})
                            abstentions[arm].append(not (nres.get("items") or []))

    summary = {}
    for arm in arms:
        rows = metrics[arm]
        lat = [r["ms"] for r in rows]
        summary[arm] = {
            "cases": len(rows),
            "recall": mean(r["recall"] for r in rows),
            "both_facts": mean(r["both_facts"] for r in rows),
            "precision": mean(r["precision"] for r in rows),
            "l0_retention": mean(l0_retained[arm]) if l0_retained[arm] else None,
            "abstention_rate": mean(abstentions[arm]) if abstentions[arm] else None,
            "mean_rounds": mean(r["rounds"] for r in rows),
            "mean_tokens": mean(r["tokens"] for r in rows),
            "p50_ms": median(lat),
            "p95_ms": _p95(lat),
        }
    return {"scope": "100 coding_lab fixtures + 20 L0 checks + 10 negative queries", "arms": summary}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
