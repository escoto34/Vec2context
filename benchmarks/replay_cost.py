"""Profile only selection overhead with an in-process constant test double."""

import json
import os
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from vec2context.checked_replay import select_checked
from vec2context.store import Record, Vault, stamp


def run(n, repeats=11):
    with (
        TemporaryDirectory() as home,
        patch.dict(os.environ, VEC_HOME=home, VEC_PROJECT="cost", VEC_E5_DIR=""),
    ):
        with Vault().open(index=False) as vault:
            now = stamp()
            for i in range(n):
                vault.save(
                    Record(
                        id=f"{i:032x}",
                        project=vault.project,
                        user=vault.user,
                        created=now,
                        updated=now,
                        version=1,
                        title=f"Record {i}",
                        content=f"Source implementation {i}",
                        source="synthetic",
                        evidence=["test"],
                    )
                )
        for passing in (False, True):
            samples = []
            for _ in range(repeats + 1):
                start = perf_counter()
                picked = select_checked(
                    [f"{i:032x}" for i in range(8)],
                    required=frozenset({"test"}),
                    check=lambda s: dict(test=passing and s.endswith(" 7")),
                    remaining_bytes=200,
                )
                samples.append((perf_counter() - start) * 1000)
                if bool(picked) != passing:
                    raise RuntimeError("Unexpected selection")
            yield dict(
                notes=n,
                passing=passing,
                median_ms=round(median(samples[1:]), 3),
                samples_ms=[round(x, 3) for x in samples[1:]],
            )


if __name__ == "__main__":
    print(json.dumps([row for size in (10, 1000, 5000) for row in run(size)]))
