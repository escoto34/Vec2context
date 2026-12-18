"""Aggregate sanitized measurements for AUDIT_GENERALIZATION. No model text is read."""

from collections import defaultdict
import json
import math
from pathlib import Path
import sys


def summary(rows):
    n = len(rows)
    successes = sum(r["solved"] for r in rows)
    p = successes / n
    z = 1.96
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    delta = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    counts = [sum(r[k] for r in rows) for k in ("input", "output")]
    seconds = sorted(r["seconds"] for r in rows)
    return dict(
        n=n,
        solved=successes,
        accuracy=round(p, 4),
        wilson95_descriptive=[
            round(max(0, center - delta), 4),
            round(min(1, center + delta), 4),
        ],
        input_tokens=counts[0],
        output_tokens=counts[1],
        total_tokens=sum(counts),
        tokens_per_success=round(sum(counts) / successes, 2) if successes else None,
        truncated=sum(r["truncated"] for r in rows),
        by_seed={
            seed: sum(r["solved"] for r in rows if r["seed"] == seed)
            for seed in (37, 83)
        },
        **{f"p{q}_seconds": seconds[math.ceil(q * n / 100) - 1] for q in (50, 95, 99)},
    )


def aggregate(path, multi):
    groups = defaultdict(lambda: defaultdict(list))
    observed = set()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        model = row["model"].split("/")[-1].split(":")[0]
        key = model, row["case"], row["arm"], row["seed"]
        if key in observed:
            raise ValueError("Duplicate trial")
        observed.add(key)
        groups[model][row["arm"]].append(row)
    expected = {(i, s) for i in ([3] if multi else range(3)) for s in (37, 83)}
    if len(groups) != 3 or any(
        len(arms) != (7 if multi else 6) for arms in groups.values()
    ):
        raise ValueError("Incomplete model matrix")
    out = {}
    for model, arms in groups.items():
        out[model] = {}
        for arm, rows in arms.items():
            if {(r["case"], r["seed"]) for r in rows} != expected:
                raise ValueError("Missing case")
            out[model][arm] = summary(rows)
    return out


def report(root):
    def read(name):
        return json.loads((root / name).read_text())

    previous = json.loads(Path(__file__).with_name("audit-adaptive.json").read_text())
    historical = {}
    for model, regimes in previous["multi_regime_evaluation"].items():
        historical[model] = {
            a: {
                k: sum(r[a][k] for r in regimes.values())
                for k in ("n", "solved", "total_input_tokens", "total_output_tokens")
            }
            for a in (
                "native",
                "auto_host",
                "progressive_toon" if model == "gemma" else "progressive_declarative",
            )
        }
    gpu = [
        tuple(map(float, line.split(",")))
        for line in (root / "gpu").read_text().splitlines()
    ]
    fit_ablation = {}
    if (root / "before_fit").exists():
        for line in (root / "before_fit").read_text().splitlines():
            row = json.loads(line)
            if row["arm"].startswith("optimized"):
                fit_ablation.setdefault(row["strategy"], []).append(row)
    return dict(
        before_fit={name: summary(rows) for name, rows in fit_ablation.items()},
        base="03d35b1",
        evidence_fix="15f8699",
        historical=historical,
        lab_host_gemma=read("gemma.json")["summary"]["lab_host"],
        coding_checks={r["case_id"]: r["checks"] for r in read("gemma.json")["trials"]},
        gpu_device_samples=dict(
            interval_s=1,
            samples=len(gpu),
            peak_MiB=max(m for m, w in gpu),
            approximate_Wh=round(sum(w for m, w in gpu) / 3600, 3),
        ),
        qa=aggregate(root / "trials", False),
        two_files=aggregate(root / "multi", True),
        retrieval=read("run"),
        oracle_e5=read("oracle"),
        progressive=read("finalprog"),
        scale=read("scale"),
        scale_events=read("events"),
        scale_events_large_cache=read("watch"),
        compact_graph=read("graph"),
        gemma_tools=read("tools"),
    )


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2, sort_keys=True))
