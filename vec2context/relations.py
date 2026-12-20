"""Bounded explicit memory graph expansion, independent of vector similarity."""

from collections import deque

from .retrieval import tokens
from .store import in_force, dump


def expand(docs, rows, *, depth, limit, budget, level=None):
    """Breadth-first traversal, preserving ranked roots and the item budget.

    Relations are untrusted links, not proof of dependency or truth. Never walk
    obsolete or low-confidence records. Never follow paths outside this vault.
    """
    if not depth or len(rows) >= limit or not rows:
        return rows
    out = list(rows)
    seen = {row["id"] for row in rows}
    queue = deque((row["id"], 0) for row in rows)
    examined = 0
    while queue and len(out) < limit and examined < 64:
        key, hop = queue.popleft()
        parent = docs.get(key)
        if hop >= depth or not _eligible(parent, level):
            continue
        for target in parent.relations:
            examined += 1
            if examined > 64:
                break
            if target in seen:
                continue
            seen.add(target)
            note = docs.get(target)
            if not _eligible(note, level):
                continue
            row = dict(id=target, title=note.title, summary=" ".join(note.content[:180].split()),
                       level=note.level, version=note.version, hop=hop + 1, via=key)
            if tokens(dump(out + [row])) > budget:
                # Do not traverse through a hidden intermediary: the reader
                # would not have the evidence chain for the next edge.
                continue
            out.append(row)
            queue.append((target, hop + 1))
            if len(out) >= limit:
                break
    return out


def _eligible(note, level):
    return (note is not None and in_force(note) and note.confidence >= 0.5
            and note.validation != "hypothesis" and level in (None, note.level))
