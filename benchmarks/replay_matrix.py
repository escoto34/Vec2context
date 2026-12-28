"""Run the documented loopback reader and replay suites, keeping answers private."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks import (
    adaptive_reader,
    checked_replay,
    coverage_eval,
    generalization_controls,
    hidden_repairs,
    local_reader,
    prior_code,
    resumed_modules,
    source_replay,
    token_calibration,
    generalization_report,
)
from benchmarks.model_matrix import MODELS
from benchmarks.coding_runner import preflight


def checked(model):
    original, retries = [], []
    for options in ({}, {"examples": True}, {"latest_example": True}):
        rows = list(checked_replay.run(model, 17, **options))
        original.extend(rows)
        retry = [r["task"] + ":" + r["arm"] for r in rows if r["stop"] == "length"]
        if retry:
            retries.extend(checked_replay.run(model, 17, retry=retry, **options))
    return dict(original=original, retries=retries)


def reader(model):
    with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
        return local_reader.run(Path(tmp) / "reader", model)


def calibration(model):
    rows = token_calibration.measure(model)
    return dict(
        rows=rows,
        summary=token_calibration.evaluate(rows),
        history=token_calibration.replay(model),
    )


def jobs(model):
    yield "checked", lambda: checked(model)
    yield "hidden", lambda: list(hidden_repairs.run(model, 17))
    yield "resumed", lambda: list(resumed_modules.run(model, 17))
    yield "labels", lambda: list(resumed_modules.run(model, 83, compare_labels=True))
    yield (
        "prior",
        lambda: list(prior_code.run(model, 17))
        + list(prior_code.run(model, 17, feedback=True)),
    )
    yield "source", lambda: list(source_replay.run(model))
    yield "coverage", lambda: coverage_eval.stress(model)
    yield "calibration", lambda: calibration(model)
    yield "reader", lambda: reader(model)


def generalization(multi):
    import subprocess

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "qa"
        with path.open("w") as out:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "benchmarks.generalization",
                    *(["--multi"] if multi else []),
                ],
                stdout=out,
                check=True,
            )
        return generalization_report.aggregate(path, multi)


def run(root):
    preflight("bwrap", None)
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    failures = []

    def collect(name, fn):
        path = root / (name + ".json")
        if path.exists():
            json.loads(path.read_text())
            return
        print(name, file=sys.stderr, flush=True)
        try:
            data = fn()
            stage = path.with_suffix(".tmp")
            stage.write_text(json.dumps(data, indent=2) + "\n")
            stage.replace(path)
        except Exception as exc:
            print(name, type(exc).__name__, str(exc)[:200], file=sys.stderr, flush=True)
            failures.append(name)

    collect("tools", generalization_controls.tools)
    for key, (model, _) in reversed(MODELS.items()):
        for name, fn in jobs(model):
            collect(key + "-" + name, fn)
    q4 = "hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q4_K_M"
    collect(
        "cutoff",
        lambda: {
            "broad64": adaptive_reader.evaluate(q4, 64, True),
            "broad192": adaptive_reader.evaluate(q4, 192, True),
            "supported192": adaptive_reader.evaluate(q4, 192),
        },
    )
    collect("qa", lambda: generalization(False))
    collect("multi", lambda: generalization(True))
    if failures:
        raise SystemExit(f"Failed groups: {failures}")


if __name__ == "__main__":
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
        run(Path(sys.argv[1]))
