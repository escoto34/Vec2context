"""Two-turn local pilot with synthetic history loss and real checkpoint reads."""

import argparse
import json
import os
import random
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from benchmarks.adaptive_eval import ollama_chat
from benchmarks.coding_runner import code_only, container_grade, preflight
from vec2context import call

RULE = "Both functions must return None for None input."
TASKS = {
    "quota": (
        "Double the integer. Subtract 1 from the result.",
        "Triple the integer. Add 7 to the result.",
    ),
    "label": (
        "Lowercase the text. Prefix the result with old:.",
        "Trim surrounding whitespace and uppercase the text. Prefix the result with V2:.",
    ),
    "delay": (
        "Round seconds down to whole minutes. Multiply the result by 10.",
        "Round nonnegative seconds up to whole minutes. Multiply the result by 3.",
    ),
}
FORMAT = """Implement two Python files. Return raw Python only, using this exact separator:
# core.py
def convert(x):
    ...
# app.py
from core import convert
def render(x):
    ...
The first instruction applies to convert, the second to render which must call convert(x)."""


def contexts(task, *, labeled=False):
    old, new = TASKS[task]
    if labeled:
        first, sep, second = new.partition(". ")
        if not sep:
            raise ValueError("Expected two contract sentences")
        new = f"core.py convert(x): {first}.\napp.py render(x): {second}"
    noise = [
        f"Ticket {i}: review unrelated dashboard layout and update test documentation."
        for i in range(24)
    ]
    with (
        TemporaryDirectory() as home,
        patch.dict(
            os.environ, VEC_HOME=home, VEC_PROJECT="module-pilot", VEC_E5_DIR=""
        ),
    ):
        draft = dict(source="fixture", evidence=["synthetic"])
        call(
            "memory_store", dict(draft, title="Invariant", level=0, content=RULE), True
        )
        for version in (old, new):
            key = call(
                "context_checkpoint",
                dict(draft, title=task, content=version, operation=uuid4().hex),
            )["items"][0]["id"]
        items = call("context_resume", dict(id=key, budget=800))["items"]
        resumed = [item.get("content") for item in items]
        if resumed != [RULE, new]:
            raise RuntimeError("Unexpected checkpoint or missing invariant")
    history = [RULE, old, *noise[:12], "Replacement requirements:", new, *noise[12:]]
    return dict(
        full="\n".join(history),
        recent="\n".join(history[-2:]),
        resume="\n".join(resumed),
    )


def grade(text, task, version, *, probe=False):
    try:
        source = code_only(text)
    except ValueError:
        source = ""
    core, _, app = source.partition("# app.py")
    # Only the isolated child compiles generated text. Each file has its own namespace.
    program = f"""import types, sys
core = types.ModuleType('core')
sys.modules['core'] = core
exec(compile({core!r},'core.py','exec'),core.__dict__)
app = types.ModuleType('app')
calls = []
original = core.convert
def traced(x):
    calls.append(x)
    return original(x)
core.convert = traced
exec(compile({app!r},'app.py','exec'),app.__dict__)
def check(pair):
    try:
        return evaluate(pair)
    except Exception:
        return dict(error=True)
def evaluate(pair):
    kind,x = pair
    if kind == 'core':
        return original(x)
    calls.clear()
    value = app.render(x)
    return [value, x is not None and x in calls]
"""
    cases = {
        "quota": [(-2, -4, -5, -6, 1), (0, 0, -1, 0, 7), (4, 8, 7, 12, 19)],
        "label": [
            (" Ab ", " ab ", "old: ab ", "AB", "V2:AB"),
            ("x", "x", "old:x", "X", "V2:X"),
            ("", "", "old:", "", "V2:"),
        ],
        "delay": [
            (0, 0, 0, 0, 0),
            (60, 1, 10, 1, 3),
            (61, 1, 10, 2, 6),
            (1, 0, 0, 1, 3),
        ],
    }
    groups = dict(
        core=[],
        integration=[],
        rule=[(["core", None], None), (["app", None], [None, False])],
    )
    # A guard in render may short-circuit before calling convert on None.
    for x, *values in cases[task]:
        c, r = values[2 * version : 2 * version + 2]
        groups["core"].append((["core", x], c))
        if probe:
            groups.setdefault("core_returns_final", []).append((["core", x], r))
        groups["integration"].append((["app", x], [r, True]))
    return container_grade(program, dict(function="check", groups=groups), "bwrap", "")


def run(model, seed, *, compare_labels=False):
    preflight("bwrap", "")
    rng = random.Random(seed)
    for task, (old, _) in TASKS.items():
        arms = contexts(task)
        if compare_labels:
            arms = dict(
                resume=arms["resume"], labeled=contexts(task, labeled=True)["resume"]
            )
        previous = ""
        for arm in ["initial", *rng.sample(list(arms), len(arms))]:
            if arm == "initial":
                prompt = RULE + "\n" + old + "\n" + FORMAT
            else:
                prompt = (
                    "Current files (obsolete):\n"
                    + previous
                    + "\nProject notes in time order:\n"
                    + arms[arm]
                    + "\nApply the latest replacement requirements, preserving standing rules.\n"
                    + FORMAT
                )
            start = perf_counter()
            reply = ollama_chat(
                model, [dict(role="user", content=prompt)], seed=seed, max_tokens=192
            )
            ms = round(1000 * (perf_counter() - start))
            text = reply["message"]["content"] or ""
            if arm == "initial":
                previous = text
            checks = grade(text, task, int(arm != "initial"))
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
                solved=all(checks.values()),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--compare-labels", action="store_true")
    args = parser.parse_args()
    for row in run(args.model, args.seed, compare_labels=args.compare_labels):
        print(json.dumps(row), flush=True)
