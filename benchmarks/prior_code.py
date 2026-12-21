"""Paired checkpoint replay with one controlled prior implementation defect."""

import argparse
import json
import random
from time import perf_counter

from benchmarks.adaptive_eval import ollama_chat
from benchmarks.coding_runner import preflight
from benchmarks.resumed_modules import FORMAT, TASKS, contexts, grade


def prior(task, broken):
    first, second = {
        "quota": ("2*x", "({}) - 1"),
        "label": ("x.lower()", "'old:' + {}"),
        "delay": ("x//60", "({}) * 10"),
    }[task]
    core = second.format(first) if broken else first
    app = "convert(x)" if broken else second.format("convert(x)")
    return (
        f"# core.py\ndef convert(x):\n    return None if x is None else {core}\n"
        f"# app.py\nfrom core import convert\ndef render(x):\n    return None if x is None else {app}"
    )


def controls():
    for task in TASKS:
        for broken in (False, True):
            checks = grade(prior(task, broken), task, 0, probe=True)
            if checks != dict(
                core=not broken, integration=True, rule=True, core_returns_final=broken
            ):
                raise RuntimeError(f"Invalid prior for {task}: {checks}")


def prompts(seed):
    rng = random.Random(seed)
    for task in TASKS:
        notes = contexts(task)["resume"]
        variants = dict(
            correct=prior(task, False), broken=prior(task, True), omitted=""
        )
        for arm in rng.sample(list(variants), len(variants)):
            yield (
                task,
                arm,
                (
                    "Current files (obsolete):\n"
                    + variants[arm]
                    + "\nProject notes in time order:\n"
                    + notes
                    + "\nApply the latest replacement requirements, preserving standing rules.\n"
                    + FORMAT
                ),
            )


def feedback_prompts(seed):
    # controls() confirms this diagnosis on the old version before generation.
    for task, arm, prompt in prompts(seed):
        if arm == "broken":
            yield (
                task,
                "feedback",
                prompt
                + (
                    "\nPrior test report: convert incorrectly returned the final application result. "
                    "Keep only the first operation in convert. Apply the second in render."
                ),
            )


def run(model, seed, *, feedback=False):
    preflight("bwrap", "")
    controls()
    cases = feedback_prompts(seed) if feedback else prompts(seed)
    for task, arm, prompt in cases:
        start = perf_counter()
        reply = ollama_chat(
            model, [dict(role="user", content=prompt)], seed=seed, max_tokens=192
        )
        ms = round(1000 * (perf_counter() - start))
        checks = grade(reply["message"]["content"] or "", task, 1, probe=True)
        final = checks.pop("core_returns_final")
        yield dict(
            model=model,
            task=task,
            arm=arm,
            seed=seed,
            input=reply["input_tokens"],
            output=reply["output_tokens"],
            ms=ms,
            stop=reply["done_reason"],
            checks=checks,
            core_returns_final=final,
            solved=all(checks.values()),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--feedback", action="store_true")
    args = parser.parse_args()
    for row in run(args.model, args.seed, feedback=args.feedback):
        print(json.dumps(row), flush=True)
