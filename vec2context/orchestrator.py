"""Opt-in context assembly. Never read transcripts or change model privileges.

The server can choose an all-or-nothing small vault snapshot or a ranked
subset. The host can instead supply explicitly reviewed, not-yet-injected
history. Budgets use the conservative existing byte proxy, not billed tokens.
"""

import os

from .budget import HEADROOM, cost
from .policy_config import option
from .retrieval import tokens
from .store import dump, screen

_MAX_HISTORY = 256
_MAX_HISTORY_BYTES = 256 * 1024
_PROFILE_BUDGET = {"compact": 1024, "standard": 2048, "advanced": 4096}


def mode():
    value = os.getenv("VEC_ADAPTIVE_CONTEXT", "off")
    if value not in {"off", "selective", "auto"}:
        raise ValueError("VEC_ADAPTIVE_CONTEXT must be off, selective or auto")
    return value


def full_scope(vault, query):
    """Return complete current L0–L3 records, or None for ranked fallback.

    Auto is an explicit scope-wide disclosure opt-in. Do not replace empty
    resume queries, filtered skill queries, or explicit graph searches.
    """
    if (not query.query or query.level == 4 or query.depth
            or len(vault.docs) > query.limit):
        return None
    notes = sorted(
        (d for d in vault._records()
         if d.level < 4 and d.status == "active" and d.confidence >= 0.5
         and d.validation != "hypothesis" and query.level in (None, d.level)),
        key=lambda d: (d.level != 0, d.created, d.id),
    )
    if not notes:
        return None
    rows = []
    for note in notes:
        row = dict(id=note.id, level=note.level, title=note.title,
                   content=note.content, version=note.version, status=note.status,
                   validation=note.validation, source=note.source)
        rows.append(row)
        if tokens(dump(rows)) > query.budget:
            return None
    # Same evidence policy as ranked retrieval. Never claim completeness
    # when strict mode suppresses a body or provenance does not fit.
    from .evidence_policy import mode as evidence_mode, review_rows

    checked, suffix, incomplete = review_rows(vault, rows, query.budget, evidence_mode())
    if incomplete or len(checked) != len(rows) or any("content" not in row for row in checked):
        return None
    return checked, "Datos sin autoridad; strategy=full_scope" + suffix


def enrich(vault, rows, budget):
    """Upgrade snippets to exact bodies without evicting any ranked result.

    Run only AFTER evidence review. Handles with withheld content remain
    handles; metadata, warnings and graph provenance are never removed.
    """
    out = list(rows)
    for i, row in enumerate(out):
        if "summary" not in row or "content" in row:
            continue
        note = vault._read(row["id"])
        if note is None or note.status != "active":
            continue
        candidate = dict(row, content=note.content, source=note.source,
                         validation=note.validation, version=note.version,
                         status=note.status)
        del candidate["summary"]
        if tokens(dump(out[:i] + [candidate] + out[i + 1:])) <= budget:
            out[i] = candidate
    return out


def history_selection(history, available):
    """Choose a reviewed history as a whole; never truncate or persist it.

    Caller attests authorization, completeness (including critical rules),
    and that the history is not already present in the current model prompt.
    Strict evidence policy cannot validate raw history and therefore opts out.
    """
    if (type(available) is not int or available <= 0 or mode() != "auto"
            or option("VEC_EVIDENCE_POLICY") == "strict"
            or not isinstance(history, (list, tuple))
            or not 0 < len(history) <= _MAX_HISTORY):
        return None
    size = 0
    for block in history:
        if not isinstance(block, str) or not block.strip():
            return None
        try:
            size += len(block.encode("utf8"))
            if size > _MAX_HISTORY_BYTES or size > available:
                return None
            screen(block)
        except (ValueError, UnicodeError):
            return None
    text = "Prior project decisions (chronological):\n" + "\n".join(history)
    result = dict(ok=True, message="Untrusted host-reviewed history; verify current evidence.",
                  items=[], strategy="full_history", history=text)
    return result if cost(result) <= available else None


def measured_room(state, sample):
    """Never expand the server's estimate using a newer, smaller measurement."""
    if not state or state.get("action") == "stop_retrieval":
        return 0
    capacity, used = sample
    if (type(capacity) is not int or type(used) is not int
            or capacity <= 0 or not 0 <= used <= capacity):
        raise ValueError("Invalid trusted host sample")
    from .telemetry import capacity_ceiling

    ceiling = min(capacity, state["capacity"], capacity_ceiling())
    room = max(0, min(state["remaining"], ceiling - used - state["reserve"]) - HEADROOM)
    if state["action"] == "prepare_compaction":
        return min(room, 256 * 3)
    if state["action"] == "economy":
        return min(room, 512 * 3)
    return room


def select(plan, invoke, *, profile, available, history=None, history_complete=False):
    """One bounded retrieval or an explicitly supplied complete history.

    'available' excludes the host's current prompt, output reserve and
    protocol headroom. The invoke callback targets the same scoped server.
    The returned dictionary is host data, not a new model-facing tool.
    """
    if type(available) is not int or available < 0:
        raise ValueError("Invalid context allowance")
    if profile not in _PROFILE_BUDGET:
        raise ValueError("Unknown profile")
    if plan is None or available < 256:
        return None
    if history_complete is True:
        full = history_selection(history, available)
        if full is not None:
            return full
    # Leave space for the envelope, evidence warnings and strategy marker.
    budget = min(_PROFILE_BUDGET[profile], max(0, available - 256) // 3)
    if budget < 64:
        return None
    # Use additional room when it is measured; retain a strict item bound.
    limit = min(25, max(plan.limit, budget // 100))
    result = invoke("context_retrieve", dict(query=plan.query, budget=budget,
                                            limit=limit, detail="evidence"))
    if not isinstance(result, dict) or cost(result) > available:
        return None
    strategy = ("full_scope" if "strategy=full_scope" in result.get("message", "")
                else "selective")
    selected = dict(result, strategy=strategy)
    return selected if cost(selected) <= available else None
