"""Offline function repair pilot. Requires Arch bubblewrap and installed Ollama models."""

import argparse
from contextlib import closing
import inspect
import json
import os
import random
import sqlite3
from time import perf_counter
from unittest.mock import patch

from benchmarks.adaptive_eval import ollama_chat
from benchmarks.coding_runner import code_only, container_grade, preflight
from benchmarks.source_replay import cards
from vec2context.retrieval import Index

# Hand-written faulty substitutes, never modifications to installed sources.
TASKS = {
    "_posixify": (
        "name",
        "name.lower().replace(' ', '-')",
        "Normalize a command name.",
        "Split on any whitespace, drop empty pieces, join with single hyphens and lowercase. Keep punctuation.",
    ),
    "_split_opt": (
        "opt",
        "(opt[:1], opt[1:])",
        "Separate an option prefix from its name as a pair.",
        "An alphanumeric first character means no prefix. Otherwise take one character, or two if the first repeats. Empty input gives two empty strings.",
    ),
    "primitive_value_to_str": (
        "value",
        "str(value)",
        "Serialize a primitive query parameter to a string.",
        "Booleans use lowercase true and false, None gives empty string, all other values use str unchanged.",
    ),
    "unquote": (
        "value",
        "value.strip(chr(34))",
        "Unquote a nonempty header string.",
        "Remove exactly one pair of surrounding double quotes if both ends match. Preserve single quotes and unmatched delimiters.",
    ),
    "_clean_inline": (
        "text",
        "str(text).strip()",
        "Clean an inline memory field.",
        "Non-strings give empty string. Delete NUL characters, then collapse all whitespace runs to a single space and trim.",
    ),
    "default_reserve": (
        "capacity",
        "capacity // 2",
        "Compute reserved generation tokens for positive integer capacity.",
        "Use integer floor of a quarter of capacity, capped at 4096 without a minimum.",
    ),
}


def references():
    from click.parser import _split_opt
    from click.utils import _posixify
    from httpx._utils import primitive_value_to_str, unquote
    from vec2context.budget import default_reserve
    from vec2context.representation import _clean_inline

    return {
        _posixify: (["A B", "x.y"], [" A  B ", "Á\tC\nZ", "", "x_y!"]),
        _split_opt: (["-a", "/b"], ["--abc", "xyz", "", "+++x", "ábc", "-"]),
        primitive_value_to_str: ([2, "x"], [True, False, None, 0, 1, 1.25, "True"]),
        unquote: (['"hi"', "abc"], ['"one', 'end"', '""x""', "'y'", '"', '"a"b"']),
        _clean_inline: ([" a ", "b"], [None, 3, "a\x00b", "a\t b\n c", False]),
        default_reserve: ([12, 1024], [1, 3, 7, 16384, 65536]),
    }


def oracle(name):
    cases = references()
    fn = next(f for f in cases if f.__name__ == name)
    return dict(
        function=name,
        groups={
            group: [(v, json.loads(json.dumps(fn(v)))) for v in values]
            for group, values in zip(("basic", "edge"), cases[fn])
        },
    )


def controls():
    """Verify the grader against each installed implementation and its mutation."""
    preflight("bwrap", "")
    for fn in references():
        name = fn.__name__
        arg, bug, _, _ = TASKS[name]
        tests = oracle(name)
        source = "from __future__ import annotations\n" + inspect.getsource(fn)
        broken = f"def {name}({arg}): return {bug}"
        positive = container_grade(source, tests, "bwrap", "")
        negative = container_grade(broken, tests, "bwrap", "")
        if not all(positive.values()) or all(negative.values()):
            raise RuntimeError(f"Invalid grader controls for {name}")
        yield dict(
            task=name,
            cases=sum(map(len, tests["groups"].values())),
            reference=positive,
            mutation=negative,
        )


def prompts(seed, *, natural=False):
    notes = [(name, spec) for name, (_, _, _, spec) in TASKS.items()]
    rng = random.Random(seed)
    rng.shuffle(notes)
    notes += [
        ("release", "Tag only after tests pass."),
        ("logging", "Avoid printing credentials."),
    ]
    with (
        patch.dict(os.environ, VEC_E5_DIR="", VEC_CODE_TERMS="0", VEC_MMR="0"),
        closing(sqlite3.connect(":memory:")) as db,
    ):
        idx = Index(db)
        idx.put_many(cards(notes, 0, len(notes)))
        for name, (arg, bug, request, _) in TASKS.items():
            hits = [
                int(r["id"], 16)
                for r in idx.search(request if natural else name, mode="F", limit=2)
            ]
            arms = dict(empty=[], recent=[6, 7], full=list(range(len(notes))), F=hits)
            for arm in rng.sample(list(arms), len(arms)):
                ids = arms[arm]
                history = "".join(f"{notes[i][0]}: {notes[i][1]}\n" for i in ids)
                prompt = (
                    history
                    + "Repair the following faulty Python function. "
                    + request
                    + " Return only the complete Python function without explanation.\n"
                    + f"def {name}({arg}):\n    return {bug}"
                )
                yield name, arm, any(notes[i][0] == name for i in ids), prompt


def retrieval_probe():
    for seed in (17, 83):
        for natural in (False, True):
            for name, arm, hit, _ in prompts(seed, natural=natural):
                if arm == "F":
                    yield dict(
                        task=name,
                        seed=seed,
                        query="request" if natural else "symbol",
                        hit=hit,
                    )


def run(model, seed):
    preflight("bwrap", "")
    for name, arm, hit, prompt in prompts(seed):
        start = perf_counter()
        reply = ollama_chat(
            model, [dict(role="user", content=prompt)], seed=seed, max_tokens=160
        )
        elapsed = round(1000 * (perf_counter() - start))
        try:
            code = code_only(reply["message"]["content"])
        except ValueError:
            code = ""
        checks = container_grade(code, oracle(name), "bwrap", "")
        yield dict(
            model=model,
            seed=seed,
            task=name,
            arm=arm,
            hit=hit,
            ms=elapsed,
            input=reply["input_tokens"],
            output=reply["output_tokens"],
            stop=reply["done_reason"],
            checks=checks,
            solved=all(checks.values()),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "model", nargs="?", help="Local Ollama tag. Omit for retrieval only."
    )
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    if args.controls and args.model:
        parser.error("Use --controls without a model")
    rows = (
        run(args.model, args.seed)
        if args.model
        else controls()
        if args.controls
        else retrieval_probe()
    )
    for row in rows:
        print(json.dumps(row), flush=True)
