"""Synthetic simultaneous policy changes across warm, reconstructed and event indexes."""
import json
import os
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from vec2context import store
from vec2context.store import Record, Vault


def run(size=5000):
    if size < 2 or size % 2:
        raise ValueError("Expected two equal groups")
    before = "2029-12-31T23:59:59+00:00"
    boundary = "2030-01-01T00:00:00+00:00"
    groups = [set(), set()]
    results = []
    with TemporaryDirectory() as root, patch.dict(
        os.environ, VEC_HOME=root, VEC_PROJECT="expiry-wave", VEC_E5_DIR="",
        VEC_VECTOR_BACKEND="exact", VEC_RECORD_CACHE="1", VEC_TRACK_USAGE="0",
    ), patch.object(store, "validity_clock", return_value=before) as clock:
        v = Vault()
        for i in range(size):
            group = i % 2
            key = f"{i:032x}"
            groups[group].add(key)
            note = Record(id=key, project=v.project, user=v.user, version=1, title="Policy",
                          content=f"Apply policy marker{i} for deployments.", source="synthetic",
                          evidence=["fixture"], created=before, updated=before,
                          **{("valid_until", "valid_from")[group]: boundary})
            (v.root / (key + ".md")).write_text(v.markdown(note))

        for events, manifest, large in ("000", "010", "100", "101", "111"):
            os.environ.update(VEC_FS_EVENTS=events, VEC_INDEX_MANIFEST=manifest,
                              VEC_LARGE_CACHE=large)
            row = dict(events=events, manifest=manifest, large_cache=large)
            for phase, group in (("seed", 0), ("idle", 0), ("transition", 1),
                                 ("after", 1), ("rollback", 0), ("rebuild", 1)):
                clock.return_value = (before, boundary)[group]
                start = perf_counter()
                with v.open(rebuild=phase in ("seed", "rebuild")):
                    row[phase + "_ms"] = round((perf_counter() - start) * 1000, 3)
                    if phase == "idle":
                        row["watch"] = v._cache.watch is not None
                        if large == "1" and not row["watch"]:
                            raise RuntimeError("Requires Linux events")
                    actual = {r[0] for r in v.db.execute("SELECT id FROM cards")}
                    if actual != groups[group] or len(v.docs) != size:
                        raise RuntimeError(f"Stale or missing policy at {phase}")
                    for mode in ("B", "F"):
                        hits = v.index.search(f"marker{group}", mode=mode)
                        if not hits or hits[0]["id"] != f"{group:032x}":
                            raise RuntimeError(f"Incorrect {mode} result at {phase}")
            results.append(row)
    return dict(notes=size, arms=results)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
