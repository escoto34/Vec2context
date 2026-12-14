"""Profile metadata reads on synthetic histories with repeated or distinct bodies."""

import json
import os
from statistics import median
from tempfile import TemporaryDirectory
import time
import tracemalloc

from vec2context import call
from vec2context.store import Record, Revision, Vault


def measure(count, distinct, track):
    with TemporaryDirectory() as tmp:
        os.environ.update(VEC_HOME=tmp, VEC_PROJECT="history", VEC_TRACK_USAGE=str(int(track)))
        vault = Vault()
        fields = dict(title="History", content="Project requirements for a parser. "*120,
                      source="fixture", evidence=["test"], updated="2026")
        history = [Revision(**dict(fields, content=fields["content"] + (str(i) if distinct else "")),
                            version=i+1) for i in range(count)]
        note = Record(**fields, id="0"*32, user=vault.user, project=vault.project,
                      version=count+1, created="2026", history=history)
        with vault.open(index=False):
            vault.save(note)
        path = vault.root / (note.id + ".md")
        call("memory_get", {"id": note.id})
        samples = []
        writes = 0
        tracemalloc.start()
        try:
            for _ in range(5):
                old = path.stat().st_ino
                start = time.perf_counter()
                result = call("memory_get", {"id": note.id})
                samples.append(1000*(time.perf_counter()-start))
                assert result["ok"]
                writes += old != path.stat().st_ino
            return dict(versions=count, distinct=distinct, tracking=track, size=path.stat().st_size,
                        replacements=writes, median_ms=median(samples), peak_bytes=tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()


if __name__ == "__main__":
    print(json.dumps([measure(250, distinct, track) for distinct in (False, True)
                      for track in (True, False)], indent=2))
