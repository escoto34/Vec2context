"""Progressive multi-round retrieval with critical-constraint preservation (Lab).

Detects insufficient initial retrieval, expands budget/fragments safely,
reformulates queries deterministically, follows exact identifiers and
explicit relations, flags temporal contradictions, prevents cycles,
stops early, and abstains when evidence is insufficient.
"""

from dataclasses import dataclass, field
import os
import re

from .budget import OVERHEAD, cost
from .evidence_policy import should_block
from .retrieval import terms, tokens
from .store import dump

_BOUNDARY_CUE = frozenset(
    "valid invalid check gate limit cap boundary edge negative zero max min "
    "retry delay timeout prune retention cache batch slow release "
    "valida invalida caducidad limite negativo maximo minimo espera respaldo "
    "reintento cache lote lento publicar".split()
)
_BOUNDARY_EXPANSION = "boundary limit threshold invalid negative maximum minimum rule"

def _requires_review(row):
    state = row.get("review")
    return should_block(state) or state == "review_requested"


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
    search_errors: int = 0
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


def _lab_switch(name):
    value = os.getenv(name, "off")
    if value not in {"on", "off"}:
        raise ValueError(f"{name} must be on or off")
    return value == "on"


def _coverage_order(rows, focus, protected, budget):
    """Reorder new peers only under pressure. Never split a linked path."""
    if (not focus or len(rows) < 3 or any(r.get("via") or r.get("relations") for r in rows)
            or tokens(dump(rows)) <= budget):
        return rows
    fixed = [r for r in rows if r["id"] in protected or r.get("level") == 0]
    pending = [r for r in rows if r["id"] not in protected and r.get("level") != 0]
    # Preserve the leading search hit on the first probe.
    if pending and not protected:
        fixed.append(pending.pop(0))
    missing = set(focus)
    remaining = 3 * budget
    for row in fixed:
        missing.difference_update(terms(_item_text(row)))
        remaining -= len(dump(row).encode()) + 2
    sizes = {r["id"]: len(dump(r).encode()) + 2 for r in pending}
    hits = {r["id"]: missing.intersection(terms(_item_text(r))) for r in pending}
    while missing and remaining > 0 and len(pending) > 1:
        candidates = [r for r in pending if sizes[r["id"]] <= remaining]
        if not candidates:
            break
        best = max(candidates, key=lambda r: len(hits[r["id"]] & missing) / sizes[r["id"]])
        if not hits[best["id"]] & missing:
            break
        fixed.append(best)
        pending.remove(best)
        missing -= hits[best["id"]]
        remaining -= sizes[best["id"]]
    return fixed + pending


def _merge_preserving_pinned(
    existing: list[dict],
    incoming: list[dict],
    pinned_ids: set[str],
    budget: int,
    focus=None,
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
            if (_requires_review(row)
                    or (row.get("version") or 0) > (prev.get("version") or 0)):
                by_id[key] = dict(row)
                return
            if (_requires_review(prev)
                    or prev.get("version") != row.get("version")):
                return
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
    pinned_keys = sorted((k for k in order if k in pinned_ids), key=lambda k: by_id[k].get("level") != 0)
    other_keys = [k for k in order if k not in pinned_ids]
    prioritized = [by_id[k] for k in pinned_keys]
    if focus:
        prioritized = _coverage_order(prioritized, focus, {r["id"] for r in existing}, budget)
    prioritized.extend(by_id[k] for k in other_keys)

    accepted: list[dict] = []
    # dump(list) adds brackets and ", " separators. For a nonempty list
    # these cost exactly two UTF-8 bytes per element, including Unicode.
    remaining = 3 * budget
    for row in prioritized:
        size = len(dump(row).encode()) + 2
        if size > remaining:
            if row["id"] not in pinned_ids:
                continue
            row = {k: v for k, v in row.items()
                   if k in {"id", "level", "version", "status", "review", "via", "hop"}}
            size = len(dump(row).encode()) + 2
            if size > remaining:
                continue
        accepted.append(row)
        remaining -= size
    return accepted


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
    initial_result: dict | None = None,
    coverage: bool | None = None,
    marginal_stop: bool | None = None,
) -> tuple[dict, RetrievalTrace]:
    """Execute bounded multi-round retrieval with pinned constraint protection."""
    trace = RetrievalTrace()
    if min(budget, max_budget, max_rounds) <= 0 or (available_bytes is not None and available_bytes < 256):
        trace.stop_reason = "budget_exhausted"
        trace.abstained = True
        return {"ok": False, "message": "Presupuesto insuficiente", "items": [], "abstained": True}, trace

    cap_budget = min(budget, max_budget)
    if available_bytes is not None:
        cap_budget = min(max_budget, (available_bytes - OVERHEAD) // 3)

    budget = min(budget, cap_budget)
    prompt_terms = set(terms(prompt))
    identifiers = extract_identifiers(prompt)
    ident_terms = set(_identifier_terms(identifiers))

    seen_queries: set[str] = set()
    pinned_ids: set[str] = set()
    items: list[dict] = []
    attempted = set()

    def fetch(key, allowance, version=None):
        # Each ID gets at most one expansion, including misses and over-budget rows.
        if key in attempted or len(attempted) >= 25:
            return None
        attempted.add(key)
        args = dict(id=key, budget=allowance)
        if version is not None:
            args["version"] = version
        response = invoke("memory_get", args)
        if not isinstance(response, dict) or not response.get("ok") or not response.get("items"):
            return None
        row = response["items"][0]
        if row.get("id") != key:
            return None
        if _requires_review(row):
            return row
        if (row.get("status") != "active"
                or row.get("validation") == "hypothesis"
                or row.get("next_offset") is not None or not row.get("content")
                or (version is not None and row.get("version") != version)):
            return None
        return row

    def run_search(q: str, search_budget: int, search_limit: int) -> list[dict]:
        norm_q = " ".join(q.split())
        if norm_q in seen_queries:
            return []
        seen_queries.add(norm_q)
        trace.rounds += 1
        trace.queries.append(norm_q)
        res = initial_result if trace.rounds == 1 and initial_result is not None else invoke(
            "context_retrieve",
            {"query": norm_q, "budget": search_budget, "limit": search_limit, "detail": "evidence"},
        )
        if not isinstance(res, dict) or not res.get("ok"):
            trace.search_errors += 1
            return []
        if res.get("priority_complete") is False:
            trace.abstained = True
            trace.stop_reason = "priority_incomplete"
            return []
        return [r for r in res.get("items") or []
                if r.get("status", "active") == "active" and r.get("validation") != "hypothesis"]

    def missing_priority():
        trace.abstained = True
        trace.stop_reason = "priority_incomplete"
        result = dict(ok=True, items=[], message="Reglas L0 incompletas", priority_complete=False,
                      strategy="progressive", abstained=True)
        if available_bytes is not None and cost(result) > available_bytes:
            result.pop("strategy")
        return result, trace

    def lost_rules(rows, merged):
        expected = {r["id"] for r in rows if r.get("level") == 0}
        return expected.difference(r["id"] for r in merged if r.get("level") == 0
                                   and (r.get("content") or r.get("summary")))

    def search_stop(rows, retained):
        # Check the original response before merging can discard a review flag.
        if trace.stop_reason == "priority_incomplete":
            return missing_priority()
        if trace.search_errors:
            trace.abstained = True
            trace.stop_reason = "search_failed"
            return dict(ok=False, items=[], message="Error de recuperación", abstained=True), trace
        if any(_requires_review(r) for r in rows):
            trace.abstained = True
            trace.stop_reason = "review_required"
            result = dict(ok=True, message="Revisión requerida; datos sin autoridad",
                          items=retained, strategy="progressive", abstained=True)
            if available_bytes is not None and cost(result) > available_bytes:
                result.update(items=[], message="Revisión requerida")
            return result, trace

    # Round 1: Initial retrieval.
    initial_q = base_query.strip() if base_query else ""
    if coverage is None:
        coverage = _lab_switch("VEC_PROGRESSIVE_COVERAGE")
    if marginal_stop is None:
        marginal_stop = _lab_switch("VEC_PROGRESSIVE_MARGINAL_STOP")
    focus = (set(terms(initial_q)) | ident_terms) if coverage and initial_q else None
    initial_items = run_search(initial_q, budget, limit)
    for row in initial_items:
        if row.get("id") and _is_critical_or_pinned(row, prompt_terms, ident_terms):
            pinned_ids.add(row["id"])
    items = _merge_preserving_pinned([], initial_items, pinned_ids, cap_budget, focus)

    if stopped := search_stop(initial_items, items):
        return stopped

    if lost_rules(initial_items, items):
        return missing_priority()

    # Check sufficiency and run bounded follow-up rounds.
    for _ in range(max_rounds - 1):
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
                        fetched = fetch(rel, min(rem_budget, 480))
                        if fetched:
                            if stopped := search_stop([fetched], []):
                                return stopped
                            target = dict(fetched, via=row.get("id"), hop=(row.get("hop") or 0) + 1)
                            if tokens(dump(items + [target])) <= cap_budget:
                                items.append(target)
                                pinned_ids.add(rel)
                                trace.relations_followed += 1
                                progressed = True
                                present.add(rel)

        # 2) Expand summary-only items into complete bodies when budget allows.
        if "summary_only" in gaps and tokens(dump(items)) < cap_budget:
            for row in list(items):
                if "summary" in row and "content" not in row and row.get("id"):
                    fetched = fetch(row["id"], min(cap_budget, 640), row.get("version"))
                    if fetched:
                        if stopped := search_stop([fetched], []):
                            return stopped
                        upgraded = dict(row, **fetched)
                        upgraded.pop("summary", None)
                        candidate = [upgraded if r is row else r for r in items]
                        if tokens(dump(candidate)) <= cap_budget:
                            items = candidate
                            trace.expanded_fragments += 1
                            progressed = True

        # 3) Exact identifier / reformulated query pass if still few items or missing identifiers.
        if trace.rounds < max_rounds and (
            not items
            or "missing_identifier_match" in gaps
            or "few_items" in gaps
            or "missing_boundary_facet" in gaps
        ):
            # Expansion may already have filled the original gaps. Never stop
            # merely because a single row contains every query term.
            if marginal_stop and progressed and not assess_sufficiency(prompt, items, min_items=min_items):
                trace.stop_reason = "marginal_stop"
                break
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
                if stopped := search_stop(more, []):
                    return stopped
                for row in more:
                    if row.get("id") and _is_critical_or_pinned(row, prompt_terms, ident_terms):
                        pinned_ids.add(row["id"])
                merged = _merge_preserving_pinned(items, more, pinned_ids, cap_budget, focus)
                if lost_rules(items + more, merged):
                    return missing_priority()
                items = merged
                if {r.get("id") for r in items} != before_ids or sum(1 for r in items if "content" in r) > before_bodies:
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
            None,
        )
        if drop_idx is None:
            break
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
