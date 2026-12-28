"""Validate and consolidate the local benchmark outputs without copying prompts."""

import argparse
from collections import Counter
import json
from pathlib import Path

from benchmarks.lab_recheck import SUITES
from benchmarks.model_matrix import MODELS, REGIMES
from benchmarks.replay_matrix import jobs
from benchmarks.offline_matrix import jobs as offline_jobs


def read(path):
    return json.loads(path.read_text())


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check_models(data, trials):
    if set(data) != set(MODELS):
        raise ValueError("Missing model")
    observed = Counter(
        (r["model"], r["case_id"], r["arm"], r["regime"]) for r in trials
    )
    if len(observed) != 360 or len(trials) != 360:
        raise ValueError("Expected 360 distinct model trials")
    for key, (model, fmt) in MODELS.items():
        if set(data[key]) != set(REGIMES):
            raise ValueError(f"Missing regime for {key}")
        for regime in REGIMES:
            from benchmarks.adaptive_eval import build_regime_cases

            cases, _, _ = build_regime_cases(regime)
            ids = {c["id"] for c in cases}
            for arm in ("native", "progressive_host"):
                rows = [
                    r
                    for r in trials
                    if r["model"] == model and r["case_id"] in ids and r["arm"] == arm
                ]
                values = data[key][regime][arm]
                if (
                    len(rows) != 10
                    or {r["case_id"] for r in rows} != ids
                    or any(
                        (r["capacity"], r["max_tokens"], r["context_format"])
                        != (4096, 512, fmt)
                        for r in rows
                    )
                    or values["n"] != 10
                    or values["solved"] != sum(r["success"] for r in rows)
                    or sum(values["errors"].values())
                    != sum(r["status"] != "completed" for r in rows)
                ):
                    raise ValueError(f"Invalid trial group {key}/{regime}/{arm}")


def collect_models(root):
    data = read(root / "models.json")
    check_models(data, lines(root / "model-work/trials.jsonl"))
    return {"models": data}


def collect_replays(root):
    path = root / "replays"
    data = {k: read(path / (k + ".json")) for k in ("tools", "qa", "multi", "cutoff")}
    for name, (model, _) in MODELS.items():
        section = {k: read(path / f"{name}-{k}.json") for k, _ in jobs(model)}
        for key, n in {
            "hidden": 24,
            "resumed": 12,
            "labels": 9,
            "prior": 12,
            "source": 36,
        }.items():
            if len(section[key]) != n:
                raise ValueError(f"Incomplete {name}/{key}")
        if (
            len(section["checked"]["original"]) != 24
            or sum(r["count"] for r in section["reader"].values()) != 87
        ):
            raise ValueError(f"Incomplete {name} checks")
        data[name] = section
    return {"replays": data}


def collect_offline(root):
    lab = read(root / "lab.json")
    names = [s for suites in SUITES.values() for s in suites] + [
        "e5_fixed",
        "e5_markdown",
        "e5_code",
    ]
    if not all(lab[k]["status"] == "measured" for k in names):
        raise ValueError("Unmeasured local suite")
    lab = {k: lab[k]["result"] for k in names}
    offline = {
        label: read(root / "offline" / f"{label}.json")
        for label, *_ in offline_jobs(root / "assets", root / "ref")
    }
    gate = offline.pop("gate")
    if not gate["ok"] or any(
        r["failed_positions"] for r in lab["journal"]["results"].values()
    ):
        raise ValueError("Regression gate or recovery failed")
    scale = {k: offline.pop(k) for k in list(offline) if k.startswith("scale_")}
    for filename, label in (
        ("scale", "default"),
        ("events", "events"),
        ("watch", "large"),
    ):
        scale["scale_5000_" + label] = read(root / filename)
    if len(scale) != 9 or any(
        r["samples"] != (40 if r["notes"] == 5000 else 100) for r in scale.values()
    ):
        raise ValueError("Incomplete scale matrix")
    retrieval = {k: lab.pop(k) for k in ("run", "e5_fixed", "e5_markdown", "e5_code")}
    retrieval.update(
        {
            k: offline.pop(k)
            for k in (
                "workflow",
                "hash-oracle",
                "e5-api",
                "late",
                "e5-oracle",
                "e5-oracle-markdown",
                "e5-oracle-code",
            )
        }
    )
    offline.update(
        coding=read(root / "coding.json"),
        risks=read(root / "risks.json"),
        controls=lines(root / "controls.jsonl"),
        hidden=lines(root / "hidden.jsonl"),
        source=lines(root / "source.jsonl"),
    )
    if [len(offline[k]) for k in ("controls", "hidden", "source")] != [6, 24, 48]:
        raise ValueError("Missing offline replay controls")
    if (
        offline["equivalence"]["comparisons"] != 6670
        or offline["coding"]["cases"] != 100
    ):
        raise ValueError("Missing comparisons")
    ablation = {
        "index": read(root / "ablation.json"),
        "api": read(root / "api.json") | read(root / "long.json"),
    }
    for backend in ("hash", "e5"):
        for fixture in ("programming", "transfer", "archive", "linked", "oracle"):
            for row in ablation["index"][backend][fixture]["results"].values():
                if len(row["p50_ms"]) != 7 or len(row["p95_ms"]) != 7:
                    raise ValueError("Missing ablation rounds")
    quality = read(root / "quality.json")
    holdout = read(root / "holdout.json")
    for budget in ("320", "800"):
        if any(row["queries"] != 475 for row in holdout[budget].values()):
            raise ValueError("Missing pooled session queries")
    for backend in ("hash", "e5"):
        for fixture, group in quality[backend].items():
            for name, scores in group["800"].items():
                run = ablation["index"][backend][fixture]["results"][name]
                if any(run[k] != v for k, v in scores.items()):
                    raise ValueError(f"Quality mismatch in {backend}/{fixture}/{name}")
    ablation.update(
        holdout=holdout,
        quality_320={
            backend: {fixture: group["320"] for fixture, group in data.items()}
            for backend, data in quality.items()
        },
    )
    return dict(
        lab=lab,
        controls=offline,
        retrieval=retrieval,
        scale=scale,
        ablation=ablation,
        paired=read(root / "paired.json"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--group", choices=("models", "replays", "offline", "all"), default="all"
    )
    args = parser.parse_args()
    output = {}
    for name, fn in [
        ("offline", collect_offline),
        ("models", collect_models),
        ("replays", collect_replays),
    ]:
        if args.group in ("all", name):
            output.update(fn(args.root))
    destination = Path("benchmarks/results")
    destination.mkdir(exist_ok=True)
    for name, data in output.items():
        (destination / f"{name}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        )


if __name__ == "__main__":
    main()
