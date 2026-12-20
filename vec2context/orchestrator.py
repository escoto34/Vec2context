"""Opt-in context assembly. Never read transcripts or change model privileges.

The server can choose an all-or-nothing small vault snapshot or a ranked
subset. The host can instead supply explicitly reviewed, not-yet-injected
history. Budgets use the conservative existing byte proxy, not billed tokens.
"""

import os

from .budget import HEADROOM, OVERHEAD, cost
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


_HISTORY_NOTICE = "Untrusted host-reviewed history; verify current evidence."


def history_selection(history, available, *, count_history=None):
    """Choose a reviewed history as a whole; never truncate or persist it.

    Caller attests authorization, completeness (including critical rules),
    and that the history is not already present in the current model prompt.
    Optional trusted local counter measures format_selection(result) as the
    host will insert it, including framing. Invalid counts decline history.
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
            if size > _MAX_HISTORY_BYTES or (count_history is None and size > available):
                return None
            screen(block)
        except (ValueError, UnicodeError):
            return None
    text = "Prior project decisions (chronological):\n" + "\n".join(history)
    result = dict(ok=True, message=_HISTORY_NOTICE,
                  items=[], strategy="full_history", history=text)
    if count_history is not None:
        try:
            measured = count_history(format_selection(result))
        except Exception:
            # A host tokenizer may raise errors containing private fragments.
            return None
        if type(measured) is not int or not 0 < measured <= available - OVERHEAD:
            return None
        return result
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


def select(plan, invoke, *, profile, available, history=None, history_complete=False, prompt=None,
           count_history=None):
    """One bounded retrieval (or progressive retrieval when opted in) or complete history.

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
        full = history_selection(history, available, count_history=count_history)
        if full is not None:
            return full
    # Leave space for the envelope, evidence warnings and strategy marker.
    budget = min(_PROFILE_BUDGET[profile], max(0, available - 256) // 3)
    if budget < 64:
        return None
    from . import progressive

    if progressive.enabled():
        limit = min(25, max(plan.limit, budget // 100))
        result, _ = progressive.progressive_retrieve(
            prompt or plan.query,
            plan.query,
            invoke,
            budget=min(budget, 480),
            max_budget=budget,
            available_bytes=available,
            limit=limit,
        )
        if not isinstance(result, dict) or cost(result) > available:
            return None
        return result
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


def format_selection(selection, *, style=None, order="dependency", detail="preserve"):
    """Format a select() result using vec2context.representation (Lab opt-in)."""
    if not isinstance(selection, dict) or not selection.get("ok") or selection.get("abstained"):
        return ""
    if selection.get("priority_complete") is False:
        return ""
    if selection.get("strategy") == "full_history":
        return _HISTORY_NOTICE + "\n" + selection.get("history", "")
    from .representation import format_context, format_mode

    chosen_style = style or (format_mode() if "VEC_CONTEXT_FORMAT" in os.environ else selection.get("context_format", "json"))
    return format_context(
        selection.get("items") or [],
        style=chosen_style,
        message=selection.get("message", ""),
        order=order,
        detail=detail,
    )


def select_success(
    plan,
    invoke,
    *,
    profile,
    available,
    prompt,
    history=None,
    history_complete=False,
    model_params_b=4.0,
    max_tokens=512,
    selector=None,
    model_family="",
    contradiction_detected=False,
):
    """Adaptive success-probability selection over stage-1 probe + history state."""
    if type(available) is not int or available < 0:
        raise ValueError("Invalid context allowance")
    if profile not in _PROFILE_BUDGET:
        raise ValueError("Unknown profile")
    if plan is None or available < 256:
        return None

    from . import progressive
    from .success_orchestrator import AdaptiveSuccessOrchestrator, extract_features, selector_mode

    budget = min(_PROFILE_BUDGET[profile], max(0, available - 256) // 3)
    if budget < 64:
        return None
    limit = min(25, max(plan.limit, budget // 100))

    # Stage-1 compact probe to inspect constraint coverage, disputes, and vault fit.
    probe = invoke("context_retrieve", dict(query=plan.query, budget=min(budget, 480),
                                           limit=limit, detail="evidence"))
    if not isinstance(probe, dict) or not probe.get("ok"):
        return None
    if probe.get("priority_complete") is False:
        return None
    probe_items = probe.get("items", [])
    vault_fits = "strategy=full_scope" in probe.get("message", "")
    feats = extract_features(
        prompt,
        available=available,
        history=history,
        history_complete=history_complete,
        vault_fits=vault_fits,
        stage1_items=probe_items,
        contradiction_detected=contradiction_detected,
        model_params_b=model_params_b,
        max_tokens=max_tokens,
    )
    orch = selector if selector is not None else AdaptiveSuccessOrchestrator(selector_mode())
    decision = orch.select(feats, available)
    chosen = decision.strategy
    if feats.contradiction_risk or feats.fresh_ratio < 1:
        chosen = "progressive"

    def finish(data, strategy, pinned=None):
        if not isinstance(data, dict) or not data.get("ok"):
            return None
        selected = dict(data, strategy=strategy, selector_decision=decision.selector,
                        used_fallback=decision.used_fallback or strategy != decision.strategy)
        if contradiction_detected:
            selected["abstained"] = True
            selected["message"] = "Revisión requerida por contradicción. " + data.get("message", "")
        family = model_family.casefold()
        if strategy != "full_history":
            if family in {"gemma", "gemma4"} and model_params_b >= 4:
                selected["context_format"] = "toon"
            elif family in {"qwen", "qwen2.5", "minicpm", "minicpm5"} and feats.model_small:
                selected["context_format"] = "declarative"
        while cost(selected) > available or len(format_selection(selected).encode()) > available:
            if pinned is None or selected.get("abstained"):
                return None
            # Selector metadata counts too. Evict only unrelated leaf results.
            rows = selected["items"]
            parents = {r.get("via") for r in rows}
            for i in reversed(range(len(rows))):
                row = rows[i]
                if row.get("level") != 0 and row["id"] not in pinned and row["id"] not in parents:
                    selected["items"] = rows[:i] + rows[i+1:]
                    break
            else:
                return None
            if not any(r.get("content") or r.get("summary") for r in selected["items"]):
                return None
        return selected

    if chosen == "none":
        return None
    if chosen == "full_history":
        full = history_selection(history, available) if history_complete is True else None
        selected = finish(full, chosen)
        if selected:
            return selected
        chosen = "progressive"
    if chosen == "full_scope" and vault_fits:
        return finish(probe, chosen)
    if chosen == "progressive":
        res, trace = progressive.progressive_retrieve(
            prompt, plan.query, invoke, initial_result=probe,
            budget=min(budget, 480), max_budget=budget,
            available_bytes=available, limit=limit,
        )
        return finish(res, chosen, set(trace.pinned_ids))
    if chosen == "selective_summary":
        # A second query for the same IDs may be suppressed by host deduplication.
        # Keep the entire reviewed set and its provenance, shortening only bodies.
        summaries = []
        for item in probe_items:
            row = dict(item)
            if "content" in row and row.get("level") != 0:
                row["summary"] = row.pop("content")[:180]
            summaries.append(row)
        return finish(dict(probe, items=summaries), chosen)
    return finish(probe, "selective_enriched")
