"""Synthetic interruption and external-edit matrix for the Markdown redo log."""

import json
import os
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vec2context.journal import PENDING, commit
from vec2context.store import Record, Vault


class InterruptedWrite(OSError):
    pass


def trial(size, position, mode):
    with TemporaryDirectory() as root, patch.dict(
        os.environ, VEC_HOME=root, VEC_PROJECT="journal-matrix"
    ):
        vault = Vault()
        records = [Record(id=f"{i:032x}", title=f"Marker {i}", project=vault.project,
                          user=vault.user, content=f"Confirmed requirement {i} for deployment.",
                          source="synthetic", evidence=["fixture"], created="2026",
                          updated="2026", version=1) for i in range(size)]
        target = vault.root / (records[position].id + ".md")
        pending = vault.root / PENDING
        save = Vault.save

        def interrupt(self, record):
            if mode == "before" and record.id == records[position].id:
                raise InterruptedWrite
            save(self, record)
            if mode == "after" and record.id == records[position].id:
                raise InterruptedWrite
            if mode == "external" and record.id == records[position - 1].id:
                target.write_text("external draft", encoding="utf8")

        try:
            with patch.object(Vault, "save", interrupt), vault.open(index=False):
                commit(vault, records)
        except InterruptedWrite:
            if mode == "external":
                raise
        except ValueError as exc:
            if mode != "external" or "Cambio externo" not in str(exc):
                raise
        else:
            return False
        if not pending.is_file():
            return False
        if mode == "external":
            if target.read_text(encoding="utf8") != "external draft":
                return False
            # Simulate the operator preserving the draft and restoring absence.
            target.rename(vault.root / "reviewed-draft")
        for _ in range(2):
            with Vault().open(index=False) as recovered:
                if dict(recovered.docs) != {r.id: r for r in records} or pending.exists():
                    return False
        return True


def run(size=8):
    results = {}
    for mode in ("before", "after", "external"):
        positions = range(1 if mode == "external" else 0, size)
        failures = [i for i in positions if not trial(size, i, mode)]
        results[mode] = dict(cases=len(positions), failed_positions=failures)
    return dict(records=size, results=results)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    if any(r["failed_positions"] for r in report["results"].values()):
        raise SystemExit("Journal recovery mismatch")
