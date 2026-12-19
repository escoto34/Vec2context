"""Paired retrieval ablation. Only synthetic vaults and optional loopback inference."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean, median
import tempfile
import time

from benchmarks.coding_lab import build, fixture_scope
from benchmarks.progressive_eval import NEGATIVE_QUERIES
from vec2context import safe
from vec2context.orchestrator import format_selection
from vec2context.preventive import plan_recall
from vec2context.progressive import progressive_retrieve
from vec2context.retrieval import terms, tokens
from vec2context.store import Record, Vault, dump, stamp

ARMS = {"baseline": (False, False), "coverage": (True, False),
        "stop": (False, True), "both": (True, True)}


def measure(arm, prompt, query, invoke, wanted, budget, pinned=None, *, rounds=3):
    coverage, stop = ARMS[arm]
    calls = []

    def counted(name, args):
        calls.append(name)
        return invoke(name, args)

    start = time.perf_counter_ns()
    result, trace = progressive_retrieve(
        prompt, query, counted, budget=budget, max_budget=budget, limit=3,
        coverage=coverage, marginal_stop=stop, max_rounds=rounds,
    )
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if not result.get("ok"):
        raise RuntimeError(trace.stop_reason)
    rows = result["items"] if not trace.abstained else []
    found = {r["id"] for r in rows if r.get("content") or r.get("summary")}
    assert tokens(dump(rows)) <= budget
    return dict(ms=elapsed, rounds=trace.rounds, calls=len(calls), reason=trace.stop_reason,
                tokens=tokens(dump(rows)), complete=wanted <= found,
                recall=len(found & wanted)/max(1, len(wanted)),
                precision=len(found & wanted)/max(1, len(found)),
                abstained=trace.abstained, l0=pinned in found if pinned else None), result


def summarize(rows):
    latency = sorted(r["ms"] for r in rows)
    return dict(cases=len(rows), reasons=dict(Counter(r["reason"] for r in rows)),
                p50_ms=median(latency), p95_ms=latency[math.ceil(.95*len(rows))-1],
                **{k: mean(values) for k in ("complete", "recall", "precision", "l0",
                                             "rounds", "calls", "tokens", "abstained")
                   if (values := [r[k] for r in rows if r[k] is not None])})


def order(index):
    arms = list(ARMS)
    n = index % len(arms)
    return arms[n:] + arms[:n]


def corpus():
    cases, fixtures, _ = build()
    results = {arm: [] for arm in ARMS}
    negatives = {arm: [] for arm in ARMS}
    settings = dict(VEC_CONTEXT_POLICY="core", VEC_EVIDENCE_POLICY="warn",
                    VEC_RELATION_DEPTH="0", VEC_INTENT_FOCUS="1",
                    VEC_ADAPTIVE_CONTEXT="selective", VEC_TRACK_USAGE="0")
    with tempfile.TemporaryDirectory() as tmp:
        for i, case in enumerate(cases):
            key = case["id"]
            prompt = case["prompt"]
            first = prompt.splitlines()[0]
            with fixture_scope(Path(tmp), key, fixtures[key], settings) as ids:
                plan = plan_recall(first, mode="conservative", profile="compact")
                pinned = None
                if i % 5 == 0:
                    with Vault().open(index=False) as vault:
                        pinned = f"{i:032x}"
                        now = stamp()
                        vault.save(Record(id=pinned, user=vault.user, project=vault.project,
                                          title="Critical safety invariant",
                                          content="Never bypass input validation or negative-bound checks.",
                                          source="policy/security.md", evidence=["Reviewed invariant"],
                                          validation="user", level=0, created=now, updated=now, version=1))
                for arm in order(i):
                    row, _ = measure(arm, prompt, plan.query if plan else first, safe,
                                     {ids["main"], ids["boundary"]}, 320, pinned)
                    results[arm].append(row)
                    if i < len(NEGATIVE_QUERIES):
                        q = NEGATIVE_QUERIES[i]
                        neg, _ = measure(arm, q, q, safe, set(), 320)
                        negatives[arm].append(neg["abstained"])
    return {arm: dict(summarize(rows), negative_abstentions=sum(negatives[arm]),
                      negative_cases=len(negatives[arm]),
                      gains=sum(b["complete"] and not a["complete"] for a, b in zip(results["baseline"], rows)),
                      losses=sum(a["complete"] and not b["complete"] for a, b in zip(results["baseline"], rows)))
            for arm, rows in results.items()}


def replay(kind, seed, arm, *, lexical=False):
    """Controlled transport: each response fits, their union exceeds the allowance."""
    name = ("Atlas", "Boreal", "Cedar", "Delta")[seed % 4]
    a, b = 11 + seed, 4 + seed
    query = f"{name} weekday weekend"
    question = f"Return the sum of {name} weekday and weekend fees."
    main = dict(id="a", content=f"{name} weekday fee is {a} credits.")
    duplicate = dict(id="b", content=f"{name} weekday fee remains {a} credits.")
    other = dict(id="c", content=f"{name} weekend fee is {b} credits.")
    expected = a + b
    wanted = {"a", "c"}
    if kind == "standalone":
        main["content"] = f"{name} weekday and weekend fees are each {a} credits."
        wanted = {"a"}
        expected = 2*a
    elif kind == "exception":
        main["content"] = f"{name} weekday and weekend default fee is {a} credits."
        other["content"] = f"{name} weekend override replaces default with {b} credits."
    elif kind == "linked":
        main["relations"] = ["c"]
        other["status"] = "active"
    elif kind != "split":
        raise ValueError(kind)
    more = [duplicate, other] if kind != "standalone" else []
    if seed % 2:
        more.reverse()
    budget = max(tokens(dump(pair)) for pair in ([main, duplicate], [main, other], more))
    assert tokens(dump([main, duplicate, other])) > budget

    if kind == "linked":
        budget = 160
        more = []

    def invoke(tool, args):
        if tool == "memory_get":
            assert kind == "linked" and args["id"] == "c"
            return dict(ok=True, items=[other])
        assert tool == "context_retrieve"
        rows = [main] if args["query"] == query else more
        assert tokens(dump(rows)) <= args["budget"]
        return dict(ok=True, items=rows)

    # Replay-only counterfactual. This fixture has exactly one initial full
    # body, no links or boundary cues and a single possible reformulation.
    skip = lexical and ARMS[arm][1] and set(terms(query)) <= set(terms(main["content"]))
    row, result = measure(arm, question, query, invoke, wanted, budget, rounds=1 if skip else 3)
    if skip:
        row["reason"] = "lexical_stop"
    return row, format_selection(result, style="json"), question, expected


def stress(model=None, seeds=4, *, lexical=False):
    output = {}
    kinds = ["standalone", "split", "exception"]
    if not lexical:
        kinds.append("linked")
    for kind in kinds:
        results = {arm: [] for arm in ARMS}
        for seed in range(seeds):
            for arm in order(seed):
                row, context, question, expected = replay(kind, seed, arm, lexical=lexical)
                if model:
                    from benchmarks.adaptive_eval import ollama_chat
                    message = f"{context}\n{question} Reply with only the integer or UNKNOWN if insufficient."
                    answer = ollama_chat(model, [dict(role="user", content=message)],
                                         seed=2026+seed, max_tokens=32)
                    row.update(correct=answer["message"]["content"].strip() == str(expected),
                               truncated=answer["done_reason"] == "length",
                               input_tokens=answer["input_tokens"], output_tokens=answer["output_tokens"])
                results[arm].append(row)
        output[kind] = {}
        for arm, rows in results.items():
            summary = summarize(rows)
            if model:
                for metric in ("correct", "truncated", "input_tokens", "output_tokens"):
                    summary[metric] = sum(r[metric] for r in rows)
            output[kind][arm] = summary
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="Installed local Ollama tag for replay only")
    parser.add_argument("--lexical", action="store_true", help="Rejected one-row stop, replay only")
    args = parser.parse_args()
    data = {"model": args.model, "lexical": args.lexical, "replay": stress(args.model, lexical=args.lexical)}
    if not args.model and not args.lexical:
        data["coding_lab"] = corpus()
    print(json.dumps(data, indent=2))
