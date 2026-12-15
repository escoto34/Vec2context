"""Prepare and score a paired model/feature-ablation experiment.

This is a runner contract, not an LLM client. Only measured usage and results
from an independent grader are accepted. Use disposable, isolated worktrees.
"""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import mean, median


# The host must enforce these settings and install the same base version in all
# MCP arms. The native arm must not have access to Vec2context at all.
_LAB = {
    "VEC_CONTEXT_POLICY": "lab",
    "VEC_PREVENTIVE_RECALL": "conservative",
    "VEC_EVIDENCE_POLICY": "warn",
    "VEC_MCP_MODEL_WRITES": "inference",
    "VEC_RELATION_DEPTH": "2",
}
_ARMS = {
    "native": {"mcp": False, "env": {}},
    "base": {"mcp": True, "env": dict(_LAB, VEC_CONTEXT_POLICY="off",
             VEC_PREVENTIVE_RECALL="off", VEC_EVIDENCE_POLICY="off",
             VEC_MCP_MODEL_WRITES="declared", VEC_RELATION_DEPTH="0")},
    "lab": {"mcp": True, "env": _LAB},
    "minus_preventive": {"mcp": True, "env": dict(_LAB, VEC_PREVENTIVE_RECALL="off")},
    "minus_evidence": {"mcp": True, "env": dict(_LAB, VEC_EVIDENCE_POLICY="off")},
    "minus_write_guard": {"mcp": True, "env": dict(_LAB, VEC_MCP_MODEL_WRITES="declared")},
    "minus_graph": {"mcp": True, "env": dict(_LAB, VEC_RELATION_DEPTH="0")},
    "strict": {"mcp": True, "env": dict(_LAB, VEC_EVIDENCE_POLICY="strict")},
}


_COMPARISONS = {
    **_ARMS,
    "empty": {"mcp": False, "env": {}},
    "core": {"mcp": True, "env": dict(_LAB, VEC_CONTEXT_POLICY="core", VEC_RELATION_DEPTH="0")},
    "host_only": {"mcp": True, "host_only": True,
                  "env": dict(_LAB, VEC_CONTEXT_POLICY="core", VEC_RELATION_DEPTH="0")},
    "focus": {"mcp": True, "env": dict(_LAB, VEC_INTENT_FOCUS="1")},
    "adaptive": {"mcp": True, "host_only": True, "adaptive": True,
                 "env": dict(_LAB, VEC_CONTEXT_POLICY="core", VEC_RELATION_DEPTH="0",
                             VEC_ADAPTIVE_CONTEXT="auto")},
}


def _rows(path):
    with Path(path).open(encoding="utf8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _write(path, rows):
    with Path(path).open("x", encoding="utf8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _unique(values, label):
    if not values or any(not isinstance(v, str) or not v.strip() for v in values) or len(set(values)) != len(values):
        raise ValueError("Expected unique nonempty " + label)


def _case(case):
    if not isinstance(case, dict) or set(case) - {"id", "prompt", "history", "fixture", "checks"}:
        raise ValueError("Invalid case")
    if any(not isinstance(case.get(k), str) or not case[k].strip() for k in ("id", "prompt", "fixture")):
        raise ValueError("Case needs id, prompt and fixture")
    if not isinstance(case.get("history"), list) or any(not isinstance(h, str) for h in case["history"]):
        raise ValueError("Case history must be an ordered list of prior session tasks")
    if not isinstance(case.get("checks"), list):
        raise ValueError("Case needs independently graded check IDs")
    _unique(case["checks"], "check IDs")
    return case


def prepare(cases, models, arms, repeats, seed):
    cases = [_case(c) for c in cases]
    _unique([c["id"] for c in cases], "case IDs")
    _unique(models, "model IDs")
    _unique(arms, "arms")
    if set(arms) - _COMPARISONS.keys() or type(repeats) is not int or not 1 <= repeats <= 30:
        raise ValueError("Unknown arm or invalid repetition count")
    runner, grader, design = [], [], []
    for model in models:
        for case in cases:
            for repetition in range(repeats):
                for arm in arms:
                    material = json.dumps([seed, model, case["id"], repetition, arm])
                    trial = hashlib.sha256(material.encode()).hexdigest()[:24]
                    runner.append(dict(id=trial, model=model, configuration=_COMPARISONS[arm],
                                       fixture=case["fixture"], history=[] if arm == "empty" else case["history"], prompt=case["prompt"]))
                    grader.append(dict(id=trial, fixture=case["fixture"], checks=case["checks"]))
                    design.append(dict(id=trial, model=model, case=case["id"], repetition=repetition,
                                       arm=arm, checks=case["checks"]))
    rng = random.Random(seed)
    rng.shuffle(runner)
    rng.shuffle(grader)
    return runner, grader, design


def _index(rows):
    _unique([row["id"] for row in rows], "trial IDs")
    return {row["id"]: row for row in rows}


def _measurement(row, expected):
    if row.get("status") not in {"completed", "error", "timeout"}:
        raise ValueError("Invalid trial status")
    checks = row.get("checks")
    if not isinstance(checks, dict) or set(checks) != set(expected) or any(type(v) is not bool for v in checks.values()):
        raise ValueError("Independent check results missing or invalid")
    for key in ("input_tokens", "output_tokens", "tool_errors"):
        value = row.get(key)
        if key not in row or (value is not None and (type(value) is not int or value < 0)):
            raise ValueError("Use a measured nonnegative integer or explicit null: " + key)
    duration = row.get("duration_seconds")
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
        raise ValueError("Invalid measured duration")
    cached = row.get("cached_input_tokens")
    if cached is not None and (type(cached) is not int or row["input_tokens"] is None or not 0 <= cached <= row["input_tokens"]):
        raise ValueError("Cache tokens must be a subset of measured input")
    return dict(status=row["status"], success=row["status"] == "completed" and all(checks.values()),
                checks=mean(checks.values()), input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"], tool_errors=row["tool_errors"],
                duration_seconds=duration, cached_input_tokens=cached)


def _measured_mean(rows, field):
    values = [row[field] for row in rows if row[field] is not None]
    return mean(values) if values else None


def score(design, results):
    trials = _index(design)
    measurements = _index(results)
    if trials.keys() != measurements.keys():
        raise ValueError("Missing or extra trials; do not silently drop failures")
    groups = defaultdict(dict)
    for trial, definition in trials.items():
        group = (definition["model"], definition["arm"])
        pair = (definition["case"], definition["repetition"])
        if pair in groups[group]:
            raise ValueError("Duplicate paired trial")
        groups[group][pair] = _measurement(measurements[trial], definition["checks"])
    summaries = {}
    for (model, arm), values in sorted(groups.items()):
        rows = list(values.values())
        n = len(rows)
        durations = sorted(r["duration_seconds"] for r in rows)
        summaries.setdefault(model, {})[arm] = {
            "p95_seconds": durations[math.ceil(.95*n)-1],
            "p99_seconds": durations[math.ceil(.99*n)-1],
            "total_seconds": sum(durations),
            "errors": sum(r["status"] == "error" for r in rows),
            "timeouts": sum(r["status"] == "timeout" for r in rows),
            "trials": n, "success_rate": mean(r["success"] for r in rows),
            "check_pass_rate": mean(r["checks"] for r in rows),
            "mean_input_tokens": _measured_mean(rows, "input_tokens"),
            "mean_output_tokens": _measured_mean(rows, "output_tokens"),
            "mean_tool_errors": _measured_mean(rows, "tool_errors"),
            "measurement_coverage": {field: sum(row[field] is not None for row in rows)
                                     for field in ("input_tokens", "output_tokens", "tool_errors", "cached_input_tokens")},
            "median_duration_seconds": median(r["duration_seconds"] for r in rows),
            "mean_cached_input_tokens": (mean(r["cached_input_tokens"] for r in rows)
                                         if all(r["cached_input_tokens"] is not None for r in rows) else None),
            "paired": {},
        }
        for baseline in ("native", "base", "lab", "empty", "core"):
            other = groups.get((model, baseline))
            if arm == baseline or other is None:
                continue
            if values.keys() != other.keys():
                raise ValueError("Unbalanced paired design")
            wins = sum(values[k]["success"] and not other[k]["success"] for k in values)
            losses = sum(other[k]["success"] and not values[k]["success"] for k in values)
            complete_usage = all(r["input_tokens"] is not None for r in [*rows, *other.values()])
            base_tokens = sum(r["input_tokens"] for r in other.values()) if complete_usage else None
            current_tokens = sum(r["input_tokens"] for r in rows) if complete_usage else None
            summaries[model][arm]["paired"][baseline] = {
                "success_wins": wins, "success_losses": losses,
                "success_delta": (wins - losses) / n,
                "input_token_savings": (1 - current_tokens / base_tokens) if base_tokens else None,
                # Savings alone are never a claim of non-inferiority.
            }
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("cases", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--model", action="append", required=True)
    p.add_argument("--arm", action="append", choices=list(_COMPARISONS))
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--seed", type=int, default=2026)
    p = sub.add_parser("score")
    p.add_argument("design", type=Path)
    p.add_argument("results", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        runner, grader, design = prepare(_rows(args.cases), args.model, args.arm or list(_ARMS), args.repeats, args.seed)
        args.output.mkdir(parents=True, exist_ok=False)
        for name, rows in (("runner", runner), ("grader", grader), ("design", design)):
            _write(args.output / (name + ".jsonl"), rows)
        print(f"Prepared {len(runner)} trials; no model has been run.")
    else:
        print(json.dumps(score(_rows(args.design), _rows(args.results)), indent=2))


if __name__ == "__main__":
    main()
