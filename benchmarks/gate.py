"""Offline regression thresholds for fixed synthetic fixtures, baseline 20850e3."""
import json
import math
import sys

from benchmarks.lab_recheck import run_one

FLOORS = {
    "B": {"recall": .90, "mrr": .90, "abstain": .75, "tokens_max": 130},
    "F": {"recall": .90, "mrr": .90, "abstain": .75, "tokens_max": 85},
}
PROGRESSIVE = {
    name: dict(cases=100, recall=recall, both_facts=both, precision=precision,
               l0_retention=1, abstention_rate=abstain, mean_tokens_max=250,
               mean_rounds_max=1.25, p95_ms_max=2000)
    for name, recall, both, precision, abstain in (
        ("core_single", .93, .87, .87, .7), ("lab_single", .93, .87, .87, .7),
        ("progressive", .94, .88, .855, .8))
}


def check(report, floors=FLOORS):
    failures = []
    for arm, rules in floors.items():
        metrics = report.get(arm) if isinstance(report, dict) else None
        if not isinstance(metrics, dict):
            failures.append(f"{arm}: missing metrics")
            continue
        for rule, bound in rules.items():
            key = rule.removesuffix("_max")
            value = metrics.get(key)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                failures.append(f"{arm}.{key}: invalid or missing")
            elif (value > bound if rule.endswith("_max") else
                  value != bound if key == "cases" else not bound <= value <= 1):
                failures.append(f"{arm}.{rule}: observed {value}, threshold {bound}")
    return failures


def main():
    failures = []
    reports = {}
    for name in ("run", "progressive_eval"):
        run = run_one(name)
        report = run.get("result")
        if run["status"] != "measured" or not isinstance(report, dict):
            failures.append(f"{name}: failed to measure")
            continue
        reports[name] = report
        if name == "run":
            if (report.get("backend"), report.get("docs"), report.get("queries")) != ("hash", 24, 29):
                failures.append("Unexpected retrieval corpus or backend")
            failures.extend(check(report))
            failures.extend(check(report, {k: {"p95_ms_max": 100} for k in FLOORS}))
        else:
            failures.extend(check(report.get("arms"), PROGRESSIVE))
    print(json.dumps(dict(ok=not failures, failures=failures, reports=reports), indent=2))
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
