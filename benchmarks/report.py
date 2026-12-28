"""Render the benchmark tables from the same snapshots as the README charts."""

from pathlib import Path
import json
from statistics import median

from benchmarks.model_charts import DATA, MODELS, REGIMES, pair


def read(key):
    return json.loads((DATA / f"{key}.json").read_text())


def table(headers, rows):
    return "\n".join(
        "| " + " | ".join(map(str, line)) + " |"
        for line in [headers, ["---"] * len(headers), *rows]
    )


def model_summary(models):
    pairs = [pair(models, key, "near_limit") for key in MODELS]
    savings = [
        100 * (1 - b["mean_input_tokens"] / a["mean_input_tokens"]) for a, b in pairs
    ]
    scores = ", ".join(
        f"{name} {a['solved']} → {b['solved']}"
        for name, (a, b) in zip(MODELS.values(), pairs, strict=True)
    )
    return (
        f"With 94 notes, the three models used **{min(savings):.1f}–{max(savings):.1f}% fewer input tokens**. "
        f"Tasks solved out of ten (full history → selected context) were {scores}."
    )


def scale_summary(data):
    default, large = (data[f"scale_10000_{key}"] for key in ("default", "large"))
    if not large["watching"]:
        raise ValueError("Inactive watcher at 10,000 notes")
    return (
        f"At 10,000 synthetic notes, median lookup took **{default['memory_search']['p50_ms']:.0f} ms** "
        f"with default settings and **{large['memory_search']['p50_ms']:.0f} ms** "
        "with Linux filesystem events and the larger record cache."
    )


def holdout_table(data):
    rows = []
    for name in data["320"]:
        row = [name]
        for budget in ("320", "800"):
            r = data[budget][name]
            row.extend(
                [
                    f"{r['recall']:.2%} · {r['tokens']:.2f}",
                    f"{r['wins']} / {r['losses']}",
                ]
            )
        rows.append(row)
    return table(
        ["Variant", "320 tokens", "Wins / losses", "800 tokens", "Wins / losses"], rows
    )


def adaptive_table(data):
    rows = []
    for backend in ("hash", "e5"):
        for fixture, group in data[backend].items():
            arms = [group["results"][name] for name in ("full", "adaptive")]
            rows.append(
                [
                    backend,
                    fixture,
                    " / ".join(f"{r['recall']:.2%}" for r in arms),
                    " / ".join(f"{r['tokens']:.2f}" for r in arms),
                ]
            )
    return table(["Backend", "Fixture", "Recall@10", "Mean tokens"], rows)


def model_table(models):
    rows = []
    for regime, title in REGIMES.items():
        for key, name in MODELS.items():
            arms = pair(models, key, regime)

            def values(field, fmt):
                return " / ".join(
                    format(r[field], fmt)
                    if (
                        not r["errors"]
                        or (field == "solved" and sum(r["errors"].values()) < r["n"])
                    )
                    and r[field] is not None
                    else "—"
                    for r in arms
                )

            rows.append(
                [
                    title,
                    name,
                    values("solved", "d"),
                    values("mean_input_tokens", ",.0f"),
                    values("p50_seconds", ".2f"),
                    values("truncated", "d"),
                    " / ".join(str(sum(r["errors"].values())) for r in arms),
                ]
            )
    return table(
        [
            "History",
            "Model",
            "Solved / 10",
            "Mean input",
            "p50 s",
            "Truncated",
            "Errors",
        ],
        rows,
    )


def retrieval_table(data):
    rows = []
    for fixture, name in [
        ("run", "Programming · hash"),
        ("e5_fixed", "Programming · E5"),
        ("hash-oracle", "Sessions · hash"),
        ("e5-oracle", "Sessions · E5"),
    ]:
        for arm in "ABCDEF":
            r = data[fixture][arm]
            rows.append(
                [
                    name,
                    arm,
                    *[f"{r[k]:.3f}" for k in ("recall", "precision", "mrr", "ndcg")],
                    f"{r['tokens']:,.1f}",
                    f"{r['savings']:.2%}",
                    "—" if r["abstain"] is None else f"{r['abstain']:.0%}",
                    f"{r['p50_ms']:.2f}",
                    f"{r['p95_ms']:.2f}",
                ]
            )
    return table(
        [
            "Fixture",
            "Arm",
            "R@10",
            "P@10",
            "MRR",
            "nDCG",
            "Tokens",
            "Saved",
            "Empty",
            "p50 ms",
            "p95 ms",
        ],
        rows,
    )


def workflow_table(data):
    rows = []
    for name, key in [("Hash", "workflow"), ("E5", "e5-api")]:
        r = data[key]
        rows.append(
            [
                name,
                f"{r['recovery']:.2%}",
                f"{r['mean_store_ms']:.2f}",
                f"{r['mean_retrieve_ms']:.2f}",
                f"{sum(r['detected'])} / {len(r['detected'])}",
            ]
        )
    return table(
        ["Backend", "Recovered", "Mean store ms", "Mean read ms", "Conflicts detected"],
        rows,
    )


def scale_table(data):
    rows = []
    for size in (1000, 5000, 10000):
        for arm in ("default", "events", "large"):
            r = data[f"scale_{size}_{arm}"]
            rows.append(
                [
                    f"{size:,}",
                    arm,
                    r["samples"],
                    "yes" if r["watching"] else "no",
                    f"{r['cold_seconds']:.2f}",
                    *[
                        f"{r['memory_search'][k]:.2f}"
                        for k in ("p50_ms", "p95_ms", "p99_ms")
                    ],
                    f"{r['peak_KiB'] / 1024:.1f}",
                ]
            )
    return table(
        [
            "Notes",
            "Mode",
            "Samples",
            "Watcher active",
            "Cold s",
            "p50 ms",
            "p95 ms",
            "p99 ms",
            "Peak MiB",
        ],
        rows,
    )


def replay_table(data):
    rows = []
    for key, name in MODELS.items():
        suite = data[key]
        for kind in (
            "reader",
            "hidden",
            "checked",
            "prior",
            "resumed",
            "labels",
            "source",
        ):
            result = suite[kind]
            if kind == "reader":
                for arm, r in result.items():
                    rows.append(
                        [
                            name,
                            kind,
                            arm,
                            round(r["count"] * r["exact_match"]),
                            r["count"],
                        ]
                    )
                continue
            if kind == "checked":
                result = result["original"]
            for arm in sorted({x["arm"] for x in result}):
                trials = [x for x in result if x["arm"] == arm]
                rows.append(
                    [
                        name,
                        kind,
                        arm,
                        sum(
                            x["correct" if kind == "source" else "solved"]
                            for x in trials
                        ),
                        len(trials),
                    ]
                )
    return table(["Model", "Suite", "Condition", "Correct", "Attempts"], rows)


def timing(samples):
    return f"{median(samples):.2f} ({min(samples):.2f}–{max(samples):.2f})"


def paired_table(data):
    return table(
        ["Workload", "Reference", "Current"],
        [
            [k.replace("_", " "), timing(r["reference"]), timing(r["current"])]
            for k, r in data.items()
            if "reference" in r
        ],
    )


def ablation_table(data, api):
    rows = []
    groups = (
        data["api"]
        if api
        else {
            k: v["oracle"]["results"]
            for k, v in data["index"].items()
            if k in ("hash", "e5")
        }
    )
    for fixture, methods in groups.items():
        for key, r in methods.items():
            scores = (
                [r["hits"], r["top1"], r["abstain"]]
                if api
                else [f"{r['recall']:.2%}", r["top1"]]
            )
            rows.append(
                [fixture, key, timing(r["p50_ms"]), *scores, f"{r['tokens']:.1f}"]
            )
    headers = (
        ["Hits / 24", "Top 1 / 24", "Empty / 5"] if api else ["Recall@10", "Top 1 / 25"]
    )
    return table(["Fixture", "Variant", "p50 ms (range)", *headers, "Tokens"], rows)


def replace_table(path, key, content):
    path = Path(path)
    start = f"<!-- {key} -->"
    end = f"<!-- /{key} -->"
    text = path.read_text()
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f"Missing unique markers for {key}")
    prefix, body = text.split(start)
    _, suffix = body.split(end)
    path.write_text(f"{prefix}{start}\n{content}\n{end}{suffix}")


def main():
    retrieval = read("retrieval")
    ablation = read("ablation")
    replace_table("README.md", "scale-summary", scale_summary(read("scale")))
    replace_table("docs/ablation.md", "holdout", holdout_table(ablation["holdout"]))
    replace_table(
        "docs/retrieval-recheck.md", "adaptive", adaptive_table(ablation["index"])
    )
    replace_table("README.md", "model-summary", model_summary(read("models")))
    for key, body in [
        ("models", model_table(read("models"))),
        ("retrieval", retrieval_table(retrieval)),
        ("workflow", workflow_table(retrieval)),
        ("scale", scale_table(read("scale"))),
        ("replays", replay_table(read("replays"))),
    ]:
        replace_table("docs/BENCHMARKS.md", key, body)
    replace_table("docs/retrieval-recheck.md", "timings", paired_table(read("paired")))
    for key in ("api", "index"):
        replace_table("docs/ablation.md", key, ablation_table(ablation, key == "api"))


if __name__ == "__main__":
    main()
