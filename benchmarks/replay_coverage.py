"""Stress the earlier contract with plausible partial implementations."""

import json
from html import escape
from itertools import product
from pathlib import PurePosixPath
from urllib.parse import quote

from benchmarks.checked_replay import TASKS, EXAMPLES, oracle, select_pair
from benchmarks.coding_runner import container_grade, preflight


# Different mistakes from the main trial, designed to pass its small development sets.
MUTANTS = {
    "url": "from urllib.parse import quote\ndef transform(x): return quote(x, safe=':')",
    "html": "def transform(x): return x.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').strip()",
    "path": "def transform(x): return x.rstrip('/').split('/')[-1]",
    "lines": "def transform(x): return x.replace('\\r','\\n').splitlines()",
}
REFERENCE = {
    "url": lambda x: quote(x, safe=""),
    "html": lambda x: escape(x, quote=False),
    "path": lambda x: PurePosixPath(x).name,
    "lines": str.splitlines,
}
AUDIT = dict(url="x:y", html="  end  ", path="lib/.", lines="abc\r\ndef")


def generated(task):
    alphabet = "ab./:<> \r\nα"
    excluded = set(TASKS[task][3] + TASKS[task][4]) | {EXAMPLES[task][0], AUDIT[task]}
    return [
        (s, REFERENCE[task](s))
        for pair in product(alphabet, repeat=2)
        if (s := "".join(pair)) not in excluded
    ]


def run():
    preflight("bwrap", "")
    for task, mutant in MUTANTS.items():
        for extra in (False, True):
            tests = oracle(task, False)
            if extra:
                tests["groups"]["pairs"] = generated(task)
            content, ms = select_pair(
                task,
                TASKS[task][0],
                mutant,
                lambda code: container_grade(code, tests, "bwrap", ""),
                frozenset(tests["groups"]),
            )
            x = AUDIT[task]
            held = dict(
                function="transform", groups=dict(extra=[(x, REFERENCE[task](x))])
            )
            passed = (
                bool(content) and container_grade(content, held, "bwrap", "")["extra"]
            )
            yield dict(
                task=task,
                pairs=extra,
                inputs=sum(map(len, tests["groups"].values())),
                selected_mutant=content == mutant,
                held_out=passed,
                selection_ms=ms,
            )


if __name__ == "__main__":
    print(json.dumps(list(run())))
