"""Paired synthetic vault openings with verified answers and rotating order."""
import json
import os
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from vec2context.store import Record, Vault


def opening(size, rounds=5):
    with TemporaryDirectory() as root, patch.dict(os.environ, VEC_HOME=root,
            VEC_PROJECT="manifest", VEC_VECTOR_BACKEND="exact", VEC_FS_EVENTS="0",
            VEC_RECORD_CACHE="0", VEC_INDEX_MANIFEST="0"):
        os.environ.pop("VEC_E5_DIR", None)
        vault = Vault()
        for i in range(size):
            note = Record(id=f"{i:032x}", title=f"Module {i}",
                          content=f"Synthetic marker{i} contains database and SQLite details.",
                          source="benchmark", evidence=["synthetic"], version=1,
                          created="2026", updated="2026", project=vault.project, user=vault.user)
            (vault.root / (note.id + ".md")).write_text(vault.markdown(note))

        def check(mode):
            os.environ["VEC_INDEX_MANIFEST"] = mode
            start = perf_counter_ns()
            with Vault().open() as v:
                elapsed = (perf_counter_ns() - start)/1e6
                assert len(v.docs) == size
                assert v.index.search("marker0", mode="B")[0]["id"] == "0"*32
                return elapsed

        path = vault.root / "index.sqlite"
        check("0")
        before = path.stat().st_size
        seed = check("1")
        after = path.stat().st_size
        timings = {"0": [], "1": []}
        for i in range(rounds):
            for mode in ("01" if i%2 == 0 else "10"):
                timings[mode].append(check(mode))
        return dict(notes=size, seed_ms=seed, bytes_before=before, bytes_after=after,
                    samples_ms=timings, median_ms={k: median(x) for k,x in timings.items()})


def interactions(size=500, repeats=5):
    """Replay metadata changes with and without a live filesystem watcher."""
    from vec2context import call
    from itertools import product

    with TemporaryDirectory() as root, patch.dict(os.environ, VEC_HOME=root,
            VEC_PROJECT="interactions", VEC_VECTOR_BACKEND="exact", VEC_RECORD_CACHE="1"):
        os.environ.pop("VEC_E5_DIR", None)
        results = []
        for usage, events, manifest in product(("1", "sidecar"), "01", "01"):
            os.environ.update(VEC_PROJECT=f"test-{usage}-{events}-{manifest}",
                              VEC_TRACK_USAGE=usage, VEC_FS_EVENTS=events,
                              VEC_INDEX_MANIFEST=manifest)
            vault = Vault()
            for i in range(size):
                record = Record(id=f"{i:032x}", title=f"Module {i}",
                                content=f"Synthetic marker{i} describes a service.",
                                source="benchmark", evidence=["test"], version=1,
                                created="2026", updated="2026", project=vault.project, user=vault.user)
                path = vault.root / (record.id + ".md")
                path.write_text(vault.markdown(record))
            if usage == "sidecar":
                with vault.open(index=False):
                    for record in list(vault._records()):
                        vault.track_read(record)
            rows = []
            with Vault().open() as active:
                if events == "1" and not active._cache.watch:
                    raise RuntimeError("Linux events required for this comparison")
            for i in range(repeats + 1):
                start = perf_counter_ns()
                with Vault().open() as current:
                    assert len(current.docs) == size
                idle = perf_counter_ns()
                key = f"{i%size:032x}"
                assert call("memory_get", {"id": key})["ok"]
                read = perf_counter_ns()
                with Vault().open() as current:
                    elapsed = perf_counter_ns() - read
                    assert current._read(key).uses == 1 + int(usage == "sidecar") + i//size
                if i:
                    rows.append([x/1e6 for x in (idle-start, read-idle, elapsed)])
            results.append(dict(tracking=usage, events=events, manifest=manifest,
                                idle_ms=median(r[0] for r in rows),
                                read_ms=median(r[1] for r in rows),
                                reopen_ms=median(r[2] for r in rows), samples_ms=rows))
        return dict(size=size, repeats=repeats, arms=results)

if __name__ == "__main__":
    print(json.dumps({"opening": [opening(n) for n in (500, 2000)],
                      "interactions": interactions()}, indent=2))
