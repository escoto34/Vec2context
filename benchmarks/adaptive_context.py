"""Deterministic pressure sweep: evidence coverage, not real-model accuracy."""

from collections import Counter
import json
from pathlib import Path
from statistics import mean, median
import tempfile
import time

from benchmarks.coding_lab import build, fixture_scope
from vec2context import safe
from vec2context.budget import cost
from vec2context.orchestrator import select
from vec2context.preventive import plan_recall
from vec2context.retrieval import tokens


def run():
    cases, fixtures, _ = build()
    results = []
    # Conservative byte-proxy allowances AFTER prompt, output and protocol reserve.
    # The complete-history control is only valid when it fits; never truncate it.
    for room in (0, 800, 1600, 4096):
        for arm in ("selective", "adaptive"):
            measures = []
            with tempfile.TemporaryDirectory() as temp:
                for case in cases:
                    fixture = fixtures[case["id"]]
                    settings = dict(VEC_CONTEXT_POLICY="core", VEC_EVIDENCE_POLICY="warn",
                                    VEC_ADAPTIVE_CONTEXT="auto" if arm == "adaptive" else "selective",
                                    VEC_RELATION_DEPTH="0", VEC_INTENT_FOCUS="1")
                    with fixture_scope(Path(temp), case["id"], fixture, settings) as ids:
                        plan = plan_recall(case["prompt"], profile="compact")
                        begin = time.perf_counter_ns()
                        result = select(plan, safe, profile="compact", available=room,
                                        history=case["history"], history_complete=True)
                        elapsed = (time.perf_counter_ns() - begin) / 1e6
                        strategy = result["strategy"] if result else "none"
                        serialized = json.dumps(result, ensure_ascii=False) if result else ""
                        wanted = {ids["main"], ids["boundary"]}
                        if strategy == "full_history":
                            # Full ordered history must contain both bodies verbatim.
                            found = {ids[n["key"]] for n in fixture["notes"]
                                     if n["key"] in {"main", "boundary"}
                                     and n["content"] in result["history"]}
                            serialized = result["history"]
                        else:
                            found = {row["id"] for row in (result or {}).get("items", [])
                                     if row.get("content") or row.get("summary")}
                        if result is not None:
                            assert cost(result) <= room
                        measures.append(dict(strategy=strategy, recall=len(found & wanted) / 2,
                                             complete=wanted <= found, estimated_tokens=tokens(serialized),
                                             ms=elapsed))
            results.append(dict(room=room, arm=arm, cases=len(measures),
                                strategy_counts=dict(Counter(m["strategy"] for m in measures)),
                                recall=mean(m["recall"] for m in measures),
                                both_facts=mean(m["complete"] for m in measures),
                                estimated_tokens=mean(m["estimated_tokens"] for m in measures),
                                median_ms=median(m["ms"] for m in measures)))
    return dict(scope="100 synthetic coding fixtures, four allowances; not LLM accuracy or actual token counts",
                results=results)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
