"""Run isolated Lab regression suites. Record missing prerequisites explicitly."""
import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "storage": ("journal", "manifest", "usage", "record_cache", "validity"),
    "retrieval": ("run", "policy_lab", "policy_transfer", "progressive_eval", "coverage_eval"),
    "context": ("adaptive_context", "context_budget", "telemetry", "model_profiles", "representation_eval"),
    "ann": ("advanced", "compaction"),
}


def run_one(name, args=(), extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VEC_")}
    with TemporaryDirectory() as tmp:
        env.update(VEC_HOME=tmp, VEC_PROJECT="lab-synthetic", OPENBLAS_NUM_THREADS="1")
        env.update(extra or {})
        process = subprocess.run([sys.executable, "-m", "benchmarks."+name, *args],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
    if process.returncode:
        print(process.stderr[-1500:], file=sys.stderr)
        return {"status": "failed", "exit": process.returncode}
    try:
        return {"status": "measured", "result": json.loads(process.stdout)}
    except ValueError:
        return {"status": "failed", "reason": "Expected one JSON document"}


def evaluate(groups, models, e5):
    report = {}
    for group, names in SUITES.items():
        for name in names:
            if group not in groups:
                report[name] = {"status": "pending"}
            elif name in {"manifest", "validity"} and find_spec("inotify_simple") is None:
                report[name] = {"status": "blocked", "reason": "events"}
            elif group == "ann" and find_spec("catboost") is None:
                report[name] = {"status": "blocked", "reason": "catboost"}
            else:
                report[name] = run_one(name)
    if e5:
        for policy in ("fixed", "markdown", "code"):
            report["e5_"+policy] = run_one("run", extra={"VEC_E5_DIR": str(e5.resolve()),
                                                       "VEC_WINDOW_POLICY": policy})
    else:
        report["e5"] = {"status": "pending"}
    if not models:
        report["ollama"] = {"status": "pending"}
    for model in models:
        report["ollama_"+model] = run_one("coverage_eval", ("--model", model))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", action="append", choices=SUITES)
    parser.add_argument("--model", action="append", help="Already installed local Ollama tag")
    parser.add_argument("--e5", type=Path, help="Already verified local model directory")
    options = parser.parse_args()
    checks = evaluate(options.suite or SUITES, options.model or [], options.e5)
    print(json.dumps(checks, indent=2))
    sys.exit(int(any(v["status"] in ("failed", "blocked") for v in checks.values())))
