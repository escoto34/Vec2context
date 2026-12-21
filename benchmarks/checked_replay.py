"""Local prior-version checks and held-out revision tasks. No model downloads."""

import argparse
from html import escape
import json
import os
from pathlib import PurePosixPath
import random
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import quote, quote_plus
from uuid import uuid4

from benchmarks.adaptive_eval import ollama_chat
from benchmarks.coding_runner import code_only, container_grade, preflight
from vec2context.checked_replay import select_checked
from vec2context.store import Record, Vault, stamp

# Old solution, mutation, revised brief, development and unseen inputs.
TASKS = {
    "url": (
        "from urllib.parse import quote\ndef transform(x): return quote(x, safe='')",
        "def transform(x): return x.replace(' ', '%20')",
        "Encode one form field using UTF-8, escaping slashes and literal plus signs. Spaces now become plus signs.",
        ["a b", "a/b", "+"],
        ["café +", "a/b?c", "ab c", "", "x~y%"],
    ),
    "html": (
        "from html import escape\ndef transform(x): return escape(x, quote=False)",
        "def transform(x): return x.replace('<','&lt;')",
        "Escape HTML text, now including both quotes. Use &quot; and &#x27; for quotes.",
        ["abc", "<&>", '"'],
        ["z<&>", "'x'", '"&', "&amp;", "α"],
    ),
    "path": (
        "from pathlib import PurePosixPath\ndef transform(x): return PurePosixPath(x).name",
        "def transform(x): return x.split('/')[-1]",
        "Return the final POSIX component after ignoring trailing slashes. Now remove its last extension using pathlib stem semantics.",
        ["a/b", "a/b/", "f.x"],
        ["x/a.tar.gz", "a/.env", "a/b.txt/", "README", "/"],
    ),
    "lines": (
        "def transform(x): return x.splitlines()",
        "def transform(x): return x.split('\\n')",
        "Split text into logical lines with Python splitlines semantics. Now retain original line endings.",
        ["a", "b\n", "x\ry"],
        ["", "a\rb", "a\r\nb\n", "x\u2028y", "end\n\n"],
    ),
}


def oracle(task, revised):
    functions = {
        "url": (lambda x: quote(x, safe=""), quote_plus),
        "html": (lambda x: escape(x, quote=False), escape),
        "path": (lambda x: PurePosixPath(x).name, lambda x: PurePosixPath(x).stem),
        "lines": (str.splitlines, lambda x: x.splitlines(True)),
    }
    fn = functions[task][int(revised)]
    values = TASKS[task][3 + int(revised)]
    return dict(
        function="transform", groups=dict(contract=[(x, fn(x)) for x in values])
    )


def check(text, task, revised):
    try:
        source = code_only(text)
    except ValueError:
        return dict(contract=False)
    return container_grade(source, oracle(task, revised), "bwrap", "")


def select_pair(task, good, bad, checker, required):
    with (
        TemporaryDirectory() as home,
        patch.dict(
            os.environ, VEC_HOME=home, VEC_PROJECT="checked-" + task, VEC_E5_DIR=""
        ),
    ):
        ids = []
        with Vault().open(index=False) as vault:
            for i, code in enumerate((good, bad)):
                now = stamp()
                key = uuid4().hex
                vault.save(
                    Record(
                        id=key,
                        project=vault.project,
                        user=vault.user,
                        created=now,
                        updated=now,
                        version=1,
                        title=f"Revision {i}",
                        content=code,
                        source="fixture",
                        evidence=["synthetic"],
                        validation="verified" if i else "inference",
                    )
                )
                ids.insert(0, key)
        start = perf_counter()
        picked = select_checked(
            ids,
            required=required,
            remaining_bytes=1000,
            check=checker,
        )
        elapsed = round((perf_counter() - start) * 1000, 2)
        return picked.content if picked else None, elapsed


def select(task):
    good, bad = TASKS[task][:2]
    content, elapsed = select_pair(
        task, good, bad, lambda code: check(code, task, False), frozenset({"contract"})
    )
    if content != good:
        raise RuntimeError(f"Selection control failed: {task}")
    return content, elapsed


EXAMPLES = {
    "url": ("a +/b", "a+%2B%2Fb"),
    "html": ("a'&b", "a&#x27;&amp;b"),
    "path": ("src/report.md/", "report"),
    "lines": ("one\ntwo", ["one\n", "two"]),
}


def run(model, seed, *, examples=False, latest_example=False, retry=()):
    preflight("bwrap", "")
    rng = random.Random(seed)
    for task, (_, bad, brief, *_) in TASKS.items():
        if retry and not any(k.startswith(task + ":") for k in retry):
            continue
        selected, ms = select(task)
        arms = dict(checked=selected, latest=bad, omitted="")
        if examples or latest_example:
            arms = (
                dict(latest_example=bad)
                if latest_example
                else dict(checked_example=selected, example="")
            )
            value, expected = EXAMPLES[task]
            brief += f" Example: transform({value!r}) == {expected!r}."
        for arm in rng.sample(list(arms), len(arms)):
            if retry and task + ":" + arm not in retry:
                continue
            prompt = (
                "Previous version for reference only:\n"
                + arms[arm]
                + "\nCurrent requirement: "
                + brief
                + "\nReturn only Python code defining transform(x) for a string x. Standard library allowed."
            )
            start = perf_counter()
            reply = ollama_chat(
                model,
                [dict(role="user", content=prompt)],
                seed=seed,
                max_tokens=384 if retry else 160,
            )
            latency = round((perf_counter() - start) * 1000)
            solved = check(reply["message"]["content"], task, True)["contract"]
            yield dict(
                task=task,
                arm=arm,
                seed=seed,
                model=model,
                solved=solved,
                input=reply["input_tokens"],
                output=reply["output_tokens"],
                selection_ms=ms if arm.startswith("checked") else None,
                model_ms=latency,
                stop=reply["done_reason"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--seed", type=int, default=17)
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--examples", action="store_true")
    phase.add_argument("--latest-example", action="store_true")
    parser.add_argument(
        "--retry",
        action="append",
        default=[],
        metavar="TASK:ARM",
        help="Run only the specified case(s) at 384 output tokens",
    )
    args = parser.parse_args()
    arms = (
        ("checked_example", "example")
        if args.examples
        else ("latest", "checked", "omitted")
    )
    if args.latest_example:
        arms = ("latest_example",)
    if set(args.retry) - {t + ":" + a for t in TASKS for a in arms}:
        parser.error("Invalid task or arm for the selected round")
    for row in run(
        args.model,
        args.seed,
        examples=args.examples,
        latest_example=args.latest_example,
        retry=args.retry,
    ):
        print(json.dumps(row), flush=True)
