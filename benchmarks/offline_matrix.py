"""Collect the offline suites outside lab_recheck, using private synthetic vaults."""

import argparse
import json
from pathlib import Path
import sys

from benchmarks.lab_recheck import run_one


def jobs(assets, baseline):
    for name in (
        "gate",
        "workflow",
        "code_identifiers",
        "generalization_controls",
        "history",
        "optimization",
        "remaining",
        "replay_cost",
        "replay_coverage",
        "repo_identifiers",
        "vector_scan",
        "expiry_wave",
    ):
        yield name, name, (), {}
    yield "equivalence", "compare_optimization", (str(baseline),), {}
    yield "lexical", "coverage_eval", ("--lexical",), {}
    for size in (1000, 10000):
        for name, env in [
            ("default", {}),
            ("events", dict(VEC_FS_EVENTS="1")),
            ("large", dict(VEC_FS_EVENTS="1", VEC_LARGE_CACHE="1")),
        ]:
            yield f"scale_{size}_{name}", "scale", ("--notes", str(size)), env
    oracle = str(assets / "oracle.json")
    dense = dict(VEC_E5_DIR=str(assets))
    yield "hash-oracle", "run", (oracle,), {}
    yield "e5-api", "workflow", (), dense
    yield "late", "late", (), dense
    yield "e5-oracle", "run", (oracle,), dense
    yield (
        "e5-oracle-markdown",
        "run",
        (oracle,),
        dict(dense, VEC_WINDOW_POLICY="markdown"),
    )
    yield "e5-oracle-code", "run", (oracle,), dict(dense, VEC_WINDOW_POLICY="code")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    failures = []
    for label, module, arguments, env in jobs(
        args.assets.resolve(), args.reference.resolve()
    ):
        print(label, file=sys.stderr, flush=True)
        row = run_one(module, arguments, env)
        if row["status"] != "measured" or (
            module == "gate" and not row["result"]["ok"]
        ):
            failures.append(label)
        else:
            (args.output / (label + ".json")).write_text(
                json.dumps(row["result"], indent=2) + "\n"
            )
    if failures:
        raise SystemExit(f"Failed benchmarks: {failures}")


if __name__ == "__main__":
    main()
