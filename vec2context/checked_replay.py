"""Opt-in host policy for reusing implementations. No MCP surface or code execution."""

from collections.abc import Callable
from dataclasses import dataclass
import re

from .evidence_policy import Review, note_hash
from .store import Vault


@dataclass(frozen=True)
class Selection:
    """Untrusted reference material. Never a requirement or a system instruction."""

    id: str
    version: int
    content: str


def _eligible(vault, ids):
    notes = [vault._read(key) for key in ids]
    notes = [n for n in notes if n and n.level == 2 and not n.scope and not n.conflicts]
    review = Review(vault, notes)
    return {
        n.id: (
            Selection(n.id, n.version, n.content),
            note_hash(n),
            (review.entries or {}).get(n.id),
        )
        for n in notes
        if review.state(n)
        in {"unanchored", "inferred", "source_matches", "value_matches"}
    }


def select_checked(
    ids: list[str],
    *,
    required: frozenset[str],
    check: Callable[[str], dict[str, bool]],
    remaining_bytes: int,
) -> Selection | None:
    """Try up to eight host-approved IDs in preference order for ONE contract.

    Call outside any vault lock. The trusted host supplies the current isolated
    test runner, including its own timeouts. Never execute notes in this process.
    Reserve space for rules, requirements and framing before calling. No results
    are persisted or trusted across calls. Exceptions abort selection.
    """
    if type(remaining_bytes) is not int or remaining_bytes < 0:
        raise ValueError("Invalid host budget")
    if (
        type(required) is not frozenset
        or not required
        or not all(type(g) is str and g.strip() for g in required)
    ):
        raise ValueError("Expected nonempty test groups")
    if (
        type(ids) is not list
        or len(ids) > 8
        or any(
            type(key) is not str or not re.fullmatch("[0-9a-f]{32}", key) for key in ids
        )
    ):
        raise ValueError("Expected at most eight note IDs")
    if not ids or not remaining_bytes:
        return None
    vault = Vault()
    root = vault.root.resolve()
    with vault.open(index=False):
        candidates = [
            snapshot
            for snapshot in _eligible(vault, dict.fromkeys(ids)).values()
            if len(snapshot[0].content.encode()) <= remaining_bytes
        ]
    for snapshot in candidates:
        candidate = snapshot[0]
        # Never hold the writer lock while waiting for a sandbox.
        if Vault().root.resolve() != root:
            return None
        results = check(candidate.content)
        if (
            type(results) is not dict
            or results.keys() != required
            or not all(v is True for v in results.values())
        ):
            continue
        current = Vault()
        if current.root.resolve() != root:
            return None
        with current.open(index=False):
            if _eligible(current, [candidate.id]).get(candidate.id) == snapshot:
                return candidate
    return None
