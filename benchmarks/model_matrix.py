"""Rerun every README model comparison in a fresh private directory."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks.adaptive_eval import (
    build_regime_cases,
    preflight,
    run_trial,
    summarize_trials,
)

MODELS = {
    "minicpm": ("hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M", "declarative"),
    "qwen": ("hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M", "declarative"),
    "gemma": ("gemma4:e4b", "toon"),
}
REGIMES = (
    "near_limit",
    "small_front",
    "medium_middle",
    "coding_middle",
    "contradiction",
    "over_window",
)


def run(root, resume=False):
    preflight("bwrap", None)
    root.mkdir(mode=0o700, parents=True, exist_ok=resume)
    checkpoint = root / "trials.jsonl"
    saved = {}
    if resume:
        for line in checkpoint.read_text().splitlines():
            row = json.loads(line)
            key = (row["model"], row["case_id"], row["arm"])
            if key in saved:
                raise ValueError("Repeated checkpoint trial")
            saved[key] = row
    results = {}
    for name, (model, fmt) in MODELS.items():
        results[name] = {}
        for regime in REGIMES:
            cases, fixtures, oracle = build_regime_cases(regime)
            rows = []
            for i, case in enumerate(cases):
                key = case["fixture"]
                for arm in ("native", "progressive_host")[:: (-1 if i % 2 else 1)]:
                    previous = saved.pop((model, case["id"], arm), None)
                    if previous is not None:
                        if (
                            previous["context_format"],
                            previous["capacity"],
                            previous["max_tokens"],
                            previous["order_mode"],
                        ) != (fmt, 4096, 512, "rank"):
                            raise ValueError("Different checkpoint protocol")
                        rows.append(previous)
                        continue
                    row = run_trial(
                        model,
                        arm,
                        case,
                        fixtures[key],
                        oracle[key],
                        context_format=fmt,
                        order_mode="rank",
                    )
                    rows.append(row)
                    with (root / "trials.jsonl").open("a") as out:
                        print(json.dumps(row), file=out)
                    print(
                        name,
                        regime,
                        i,
                        arm,
                        row["status"],
                        row["error_type"],
                        row["success"],
                        round(row["duration_seconds"], 1),
                        file=sys.stderr,
                        flush=True,
                    )
            summary = summarize_trials(rows)
            for arm, metrics in summary.items():
                metrics["errors"] = dict(
                    Counter(
                        r["error_type"] or r["status"]
                        for r in rows
                        if r["arm"] == arm and r["status"] != "completed"
                    )
                )
            results[name][regime] = summary
            (root / "partial.json").write_text(json.dumps(results, indent=2))
    if saved:
        raise ValueError("Unexpected checkpoint trials")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    with (
        TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            {
                **{k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
                "VEC_HOME": tmp,
            },
            clear=True,
        ),
    ):
        print(json.dumps(run(args.directory, args.resume), indent=2))
