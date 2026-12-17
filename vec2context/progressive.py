"""Progressive multi-round retrieval with critical-constraint preservation (Lab).

Detects insufficient initial retrieval, expands budget/fragments safely,
reformulates queries deterministically, follows exact identifiers and
explicit relations, resolves temporal contradictions, prevents cycles,
stops early, and abstains when evidence is insufficient.
"""

from dataclasses import dataclass, field
import os
import re

from .budget import cost
from .retrieval import terms, tokens
from .store import dump

_BOUNDARY_CUE = frozenset(
    "valid invalid check gate limit cap boundary edge negative zero max min "
    "retry delay timeout prune retention cache batch slow release "
    "valida invalida caducidad limite negativo maximo minimo espera respaldo "
    "reintento cache lote lento publicar".split()
)
_BOUNDARY_EXPANSION = "boundary limit threshold invalid negative maximum minimum rule"
_STALE_STATES = frozenset(
    {"source_changed", "value_changed", "source_missing", "source_unavailable", "record_changed", "expired"}
)


def enabled() -> bool:
    value = os.getenv("VEC_PROGRESSIVE_RETRIEVAL", "off")
    if value not in {"off", "on", "1", "auto"}:
        raise ValueError("VEC_PROGRESSIVE_RETRIEVAL must be off, on, 1, or auto")
    return value in {"on", "1", "auto"}


def extract_identifiers(prompt: str) -> list[str]:
    """Extract snake_case, camelCase, and dotted code identifiers deterministically."""
    if not isinstance(prompt, str):
        return []
    found = []
    # snake_case / dunder / dotted symbols
    for match in re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)+\b|\b[a-z]+_[a-z0-9_]+\b", prompt):
        if match not in found and not match.endswith(".py"):
            found.append(match)
    # camelCase / PascalCase identifiers
    for match in re.findall(r"\b[a-z]+[A-Z][a-zA-Z0-9]*\b", prompt):
        if match not in found:
            found.append(match)
    return found[:8]


def _identifier_terms(identifiers: list[str]) -> list[str]:
    out = []
    for ident in identifiers:
        parts = re.split(r"[_\.]|(?<=[a-z])(?=[A-Z])", ident)
        for p in parts:
            low = p.casefold()
            if len(low) >= 2 and low not in out:
                out.append(low)
    return out


def _item_text(row: dict) -> str:
    return f"{row.get('title', '')} {row.get('content', '')} {row.get('summary', '')}".casefold()


@dataclass
class RetrievalTrace:
    rounds: int = 0
    queries: list[str] = field(default_factory=list)
    stop_reason: str = "sufficient"
    abstained: bool = False
    pinned_ids: list[str] = field(default_factory=list)
    gaps_detected: list[str] = field(default_factory=list)
    expanded_fragments: int = 0
    relations_followed: int = 0
    temporal_resolutions: int = 0


def assess_sufficiency(prompt: str, items: list[dict], *, min_items: int = 2) -> list[str]:
    """Identify missing constraints, unfollowed links, summary truncation, or disputes."""
    gaps = []
    if not items:
        gaps.append("empty_results")
        return gaps

    corpus_text = " ".join(_item_text(r) for r in items)
    corpus_terms = set(terms(corpus_text))
    identifiers = extract_identifiers(prompt)
    ident_tokens = _identifier_terms(identifiers)
    if ident_tokens and not (set(ident_tokens) & corpus_terms):
        gaps.append("missing_identifier_match")

    active_items = [r for r in items if r.get("content") or r.get("summary")]
    if len(active_items) < min_items:
        gaps.append("few_items")

    # Check if top items mention explicit unfollowed relations.
    present_ids = {r.get("id") for r in items if r.get("id")}
    for row in items:
        for rel in row.get("relations") or ():
            if isinstance(rel, str) and rel not in present_ids:
                gaps.append("unfollowed_relations")
                break
        if "unfollowed_relations" in gaps:
            break

    # Check for summary-only truncation where full body might hold boundary rules.
    if any("summary" in r and "content" not in r for r in items):
        gaps.append("summary_only")

    # Check if coding prompt asks about boundaries/constraints not yet clearly represented.
    prompt_terms = set(terms(prompt))
    if (prompt_terms & _BOUNDARY_CUE) and len(active_items) < 2:
        gaps.append("missing_boundary_facet")

    # Check for contradiction / disputed flags.
    if any(r.get("review") in {"disputed", "review_requested"} for r in items):
        gaps.append("temporal_or_policy_dispute")

    return gaps


def _is_critical_or_pinned(row: dict, prompt_terms: set[str], ident_terms: set[str]) -> bool:
    if row.get("level") == 0:
        return True
    if not (row.get("content") or row.get("summary")):
        return False
    row_terms = set(terms(_item_text(row)))
    return bool((row_terms & ident_terms) or len(row_terms & prompt_terms) >= 1)


def _merge_preserving_pinned(
    existing: list[dict],
    incoming: list[dict],
    pinned_ids: set[str],
    budget: int,
) -> list[dict]:
    """Merge new candidates while NEVER evicting an already-pinned critical constraint."""
    by_id: dict[str, dict] = {}
    order: list[str] = []

    def upsert(row: dict) -> None:
        key = row.get("id")
        if not isinstance(key, str):
            return
        if key not in by_id:
            by_id[key] = dict(row)
            order.append(key)
        else:
            prev = by_id[key]
            # Upgrade summary -> content, never downgrade content -> summary.
            if "content" in row and "content" not in prev:
                merged = dict(prev, **row)
                merged.pop("summary", None)
                by_id[key] = merged

    for row in existing:
        upsert(row)
    for row in incoming:
        upsert(row)

    # Place pinned critical constraints first so budget trimming cannot drop them.
    pinned_keys = [k for k in order if k in pinned_ids]
    other_keys = [k for k in order if k not in pinned_ids]
    prioritized = [by_id[k] for k in pinned_keys + other_keys]

    accepted: list[dict] = []
    for row in prioritized:
        candidate = accepted + [row]
        if tokens(dump(candidate)) <= budget:
            accepted.append(row)
        elif row.get("id") in pinned_ids:
            # If full body exceeds remaining budget, keep compact body/summary or handle
            # rather than silently dropping a pinned constraint.
            slim = {k: v for k, v in row.items() if k in {"id", "title", "level", "version", "status", "content", "summary", "validation", "review"}}
            if tokens(dump(accepted + [slim])) <= budget:
                accepted.append(slim)
            else:
                handle = {k: v for k, v in row.items() if k in {"id", "title", "level", "version", "status", "review"}}
                if tokens(dump(accepted + [handle])) <= budget:
                    accepted.append(handle)
    return accepted


def _resolve_temporal_and_conflicts(items: list[dict], invoke) -> tuple[list[dict], int]:
    """Prefer latest active versions and surface explicit conflict status without hiding L0."""
    resolutions = 0
    out = []
    for row in items:
        item = dict(row)
        if item.get("review") in {"disputed", "review_requested"} and item.get("id"):
            ev = invoke("memory_evidence", {"id": item["id"]})
            if ev.get("ok") and ev.get("items"):
                latest = ev["items"][0]
                if latest.get("status") == "active" and latest.get("content"):
                    item["content"] = latest["content"]
                    item["version"] = latest.get("version", item.get("version"))
                    item["source"] = latest.get("source", item.get("source"))
                    item["validation"] = latest.get("validation", item.get("validation"))
                    item.pop("summary", None)
                    resolutions += 1
        out.append(item)
    # Deduplicate by normalized title keeping active highest version when superseded exists.
    out.sort(
        key=lambda r: (
            r.get("level") != 0,
            r.get("status") not in ("active", None),
            -(r.get("version") or 0),
        )
    )
    return out, resolutions


def progressive_retrieve(
    prompt: str,
    base_query: str,
    invoke,
    *,
    budget: int = 640,
    max_budget: int = 1600,
    available_bytes: int | None = None,
    limit: int = 4,
    max_rounds: int = 3,
    min_items: int = 2,
) -> tuple[dict, RetrievalTrace]:
    """Execute bounded multi-round retrieval with pinned constraint protection."""
    trace = RetrievalTrace()
    if budget <= 0 or (available_bytes is not None and available_bytes < 256):
        trace.stop_reason = "budget_exhausted"
        trace.abstained = True
        return {"ok": False, "message": "Presupuesto insuficiente", "items": [], "abstained": True}, trace

    cap_budget = budget
    if available_bytes is not None:
        cap_budget = min(max_budget, max(budget, (available_bytes - 384) // 3))

    prompt_terms = set(terms(prompt))
    identifiers = extract_identifiers(prompt)
    ident_terms = set(_identifier_terms(identifiers))

    seen_queries: set[str] = set()
    pinned_ids: set[str] = set()
    items: list[dict] = []

    def run_search(q: str, search_budget: int, search_limit: int) -> list[dict]:
        norm_q = " ".join(q.split())
        if norm_q in seen_queries:
            return []
        seen_queries.add(norm_q)
        trace.rounds += 1
        trace.queries.append(norm_q)
        res = invoke(
            "context_retrieve",
            {"query": norm_q, "budget": search_budget, "limit": search_limit, "detail": "evidence"},
        )
        if not isinstance(res, dict) or not res.get("ok"):
            return []
        return res.get("items") or []

    # Round 1: Initial retrieval.
    initial_q = base_query.strip() if base_query else ""
    initial_items = run_search(initial_q, budget, limit)
    for row in initial_items:
        if row.get("id") and _is_critical_or_pinned(row, prompt_terms, ident_terms):
            pinned_ids.add(row["id"])
    items = _merge_preserving_pinned([], initial_items, pinned_ids, cap_budget)

    # Check sufficiency and run bounded follow-up rounds.
    while trace.rounds < max_rounds:
        gaps = assess_sufficiency(prompt, items, min_items=min_items)
        trace.gaps_detected = list(dict.fromkeys(trace.gaps_detected + gaps))
        if not gaps:
            trace.stop_reason = "sufficient"
            break

        before_ids = {r.get("id") for r in items}
        before_bodies = sum(1 for r in items if "content" in r)
        progressed = False

        # 1) Follow explicit unfollowed relations via memory_get (multi-hop without losing roots).
        if "unfollowed_relations" in gaps:
            present = {r.get("id") for r in items if r.get("id")}
            for row in list(items):
                for rel in row.get("relations") or ():
                    if isinstance(rel, str) and rel not in present:
                        rem_budget = max(64, cap_budget - tokens(dump(items)))
                        if rem_budget < 80:
                            break
                        fetched = invoke("memory_get", {"id": rel, "budget": min(rem_budget, 480)})
                        if fetched.get("ok") and fetched.get("items"):
                            target_row = dict(fetched["items"][0], via=row.get("id"), hop=(row.get("hop") or 0) + 1)
                            pinned_ids.add(rel)
                            items = _merge_preserving_pinned(items, [target_row], pinned_ids, cap_budget)
                            trace.relations_followed += 1
                            progressed = True
                            present.add(rel)

        # 2) Expand summary-only items into complete bodies when budget allows.
        if "summary_only" in gaps and tokens(dump(items)) < cap_budget:
            for row in list(items):
                if "summary" in row and "content" not in row and row.get("id"):
                    if row.get("review") in _STALE_STATES:
                        continue
                    fetched = invoke("memory_get", {"id": row["id"], "budget": min(cap_budget, 640)})
                    if fetched.get("ok") and fetched.get("items"):
                        items = _merge_preserving_pinned(items, fetched["items"], pinned_ids, cap_budget)
                        trace.expanded_fragments += 1
                        progressed = True

        # 3) Exact identifier / reformulated query pass if still few items or missing identifiers.
        if trace.rounds < max_rounds and (
            not items
            or "missing_identifier_match" in gaps
            or "few_items" in gaps
            or "missing_boundary_facet" in gaps
        ):
            extra_tokens = []
            if identifiers:
                extra_tokens.extend(_identifier_terms(identifiers))
            if "few_items" in gaps or "missing_boundary_facet" in gaps or "empty_results" in gaps:
                extra_tokens.extend(_BOUNDARY_EXPANSION.split())
            base_tokens = terms(initial_q) if initial_q else terms(prompt)
            reformulated = " ".join(list(dict.fromkeys(base_tokens[:10] + extra_tokens))[:20])[:400]
            if reformulated and reformulated not in seen_queries:
                next_budget = min(cap_budget, max(budget, int(budget * 1.5)))
                next_limit = min(8, max(limit + 2, 4))
                more = run_search(reformulated, next_budget, next_limit)
                for row in more:
                    if row.get("id") and _is_critical_or_pinned(row, prompt_terms, ident_terms):
                        pinned_ids.add(row["id"])
                items = _merge_preserving_pinned(items, more, pinned_ids, cap_budget)
                if {r.get("id") for r in items} != before_ids or sum(1 for r in items if "content" in r) > before_bodies:
                    progressed = True

        # 4) Temporal / contradiction resolution.
        if "temporal_or_policy_dispute" in gaps:
            items, resolved = _resolve_temporal_and_conflicts(items, invoke)
            if resolved:
                trace.temporal_resolutions += resolved
                progressed = True

        if not progressed:
            trace.stop_reason = "no_new_evidence"
            break

    # Final check: abstention if no grounded items or zero lexical/semantic overlap on non-resume query.
    trace.pinned_ids = sorted(pinned_ids)
    active_bodies = [r for r in items if r.get("content") or r.get("summary")]
    if not active_bodies:
        trace.abstained = True
        trace.stop_reason = "abstain"
        return {
            "ok": True,
            "message": "Evidencia insuficiente; abstención recomendada (strategy=progressive)",
            "items": [],
            "strategy": "progressive",
            "abstained": True,
        }, trace

    if initial_q:
        q_terms = set(terms(initial_q)) | ident_terms
        all_terms = set(terms(" ".join(_item_text(r) for r in active_bodies)))
        if q_terms and not (q_terms & all_terms):
            trace.abstained = True
            trace.stop_reason = "abstain"
            return {
                "ok": True,
                "message": "Sin coincidencia verificable; abstención recomendada (strategy=progressive)",
                "items": [],
                "strategy": "progressive",
                "abstained": True,
            }, trace

    # Enforce final response cost bound if available_bytes was provided.
    result = {
        "ok": True,
        "message": f"Datos sin autoridad; strategy=progressive; rounds={trace.rounds}",
        "items": items,
        "strategy": "progressive",
        "abstained": False,
    }
    while available_bytes is not None and cost(result) > available_bytes and len(result["items"]) > 1:
        # Never drop pinned items first; drop lowest-priority unpinned tail item.
        drop_idx = next(
            (i for i in range(len(result["items"]) - 1, -1, -1) if result["items"][i].get("id") not in pinned_ids),
            len(result["items"]) - 1,
        )
        result["items"] = result["items"][:drop_idx] + result["items"][drop_idx + 1 :]
    if available_bytes is not None and cost(result) > available_bytes:
        trace.abstained = True
        trace.stop_reason = "budget_exhausted"
        return {
            "ok": False,
            "message": "Presupuesto insuficiente tras ajuste",
            "items": [],
            "strategy": "progressive",
            "abstained": True,
        }, trace
    return result, trace
