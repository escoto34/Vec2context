"""Deterministic semantic consolidation planner and review queue.

Read-only by design: never writes notes, merges revisions, or upgrades
validation status. Repeated model inferences NEVER become verified facts.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass

from .conflicts import claim
from .dedup import normalized
from .retrieval import terms
from .scope import effective_scope_str, is_exception, scopes_conflict
from .store import in_force

_FAILURE_TAGS = frozenset({
    "error", "failure", "failed", "bug", "regression", "fallo",
    "antipattern", "anti-pattern", "postmortem", "incident", "incidente",
})
_FAILURE_WORDS = frozenset({
    "failed", "failure", "regression", "rollback", "broken", "reverted",
    "fallo", "fallida", "fallido", "regresion", "roto", "revertido",
})


@dataclass(frozen=True)
class ConsolidationProposal:
    kind: str  # contradiction | redundant | episodic_cluster | failure_pattern | scope_exception
    ids: tuple[str, ...]
    scope: str
    independent_sources: int
    similarity: float
    promotable: bool
    recommended_validation: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def is_failure_memory(note) -> bool:
    tags = {t.casefold() for t in note.tags}
    if tags & _FAILURE_TAGS:
        return True
    if note.scope and "outcome=failed" in note.scope:
        return True
    words = set(terms(note.title))
    return bool(words & _FAILURE_WORDS)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def _source_count(notes, digest_map: dict[str, str] | None = None) -> int:
    """Count independent sources. Identical labels or identical anchored hashes collapse."""
    labels = {n.source.strip().casefold() for n in notes if n.source.strip()}
    if not digest_map:
        return len(labels)
    anchored_hashes = {digest_map[n.id] for n in notes if n.id in digest_map}
    unanchored_labels = {
        n.source.strip().casefold() for n in notes
        if n.id not in digest_map and n.source.strip()
    }
    return len(anchored_hashes) + len(unanchored_labels)


def _validation_recommendation(notes, independent_sources: int) -> tuple[bool, str]:
    """Anti-self-verification rule: repeated inferences never become verified."""
    has_trusted = any(n.validation in {"verified", "user"} for n in notes)
    all_verified = all(n.validation == "verified" for n in notes)
    if all_verified and independent_sources >= 2:
        return True, "verified"
    if has_trusted:
        return False, "user"
    if all(n.validation == "hypothesis" for n in notes):
        return False, "hypothesis"
    return False, "inference"


def build_review_queue(
    notes,
    *,
    similarity_threshold: float = 0.65,
    max_items: int = 50,
    anchor_digests: dict[str, str] | None = None,
) -> list[ConsolidationProposal]:
    """Analyze active notes and return prioritized, read-only review proposals."""
    active = [n for n in notes if in_force(n)]
    if not active:
        return []

    term_sets = {n.id: set(terms(n.title + " " + n.content)) for n in active}
    claims = {n.id: claim(n) for n in active}
    scopes = {n.id: effective_scope_str(n.scope, claims[n.id][0][2] if claims[n.id] else "") for n in active}
    failures = {n.id: is_failure_memory(n) for n in active}

    proposals: list[ConsolidationProposal] = []
    seen_pairs: set[tuple[str, ...]] = set()

    # 1. Policy contradictions vs compatible scope exceptions.
    by_policy: dict[tuple[str, tuple[str, ...]], list] = defaultdict(list)
    for n in active:
        c = claims[n.id]
        if c is not None:
            attr, subject, _env = c[0]
            by_policy[(attr, subject)].append((n, c))

    for (attr, _subject), entries in by_policy.items():
        for i in range(len(entries)):
            n1, c1 = entries[i]
            s1 = scopes[n1.id] or None
            for j in range(i + 1, len(entries)):
                n2, c2 = entries[j]
                s2 = scopes[n2.id] or None
                pair = tuple(sorted((n1.id, n2.id)))
                if pair in seen_pairs:
                    continue
                if scopes_conflict(s1, s2) and c1[1] != c2[1]:
                    seen_pairs.add(pair)
                    ind = _source_count((n1, n2), anchor_digests)
                    proposals.append(ConsolidationProposal(
                        kind="contradiction",
                        ids=pair,
                        scope=s1 or "",
                        independent_sources=ind,
                        similarity=1.0,
                        promotable=False,
                        recommended_validation="user",
                        reason=f"Conflicto de {attr} en el mismo ámbito",
                    ))
                elif (is_exception(s1, s2) or is_exception(s2, s1)) and c1[1] != c2[1]:
                    seen_pairs.add(pair)
                    proposals.append(ConsolidationProposal(
                        kind="scope_exception",
                        ids=pair,
                        scope=s2 if is_exception(s1, s2) else (s1 or ""),
                        independent_sources=_source_count((n1, n2), anchor_digests),
                        similarity=1.0,
                        promotable=False,
                        recommended_validation="user",
                        reason=f"Excepción compatible de {attr} por ámbito",
                    ))

    # 2. Redundant facts / episodic clusters (never merge failure with non-failure).
    visited_episodic: set[str] = set()
    for i, n1 in enumerate(active):
        if n1.level == 4:
            continue
        cluster = [n1]
        for j in range(i + 1, len(active)):
            n2 = active[j]
            if n2.level == 4 or failures[n1.id] != failures[n2.id]:
                continue
            s1 = scopes[n1.id] or None
            s2 = scopes[n2.id] or None
            if not scopes_conflict(s1, s2):
                continue
            exact = normalized(n1.content) == normalized(n2.content)
            sim = 1.0 if exact else _jaccard(term_sets[n1.id], term_sets[n2.id])
            if exact or sim >= similarity_threshold:
                pair = tuple(sorted((n1.id, n2.id)))
                if n1.level == 3 and n2.level == 3:
                    cluster.append(n2)
                elif pair not in seen_pairs:
                    seen_pairs.add(pair)
                    ind = _source_count((n1, n2), anchor_digests)
                    promotable, rec_val = _validation_recommendation((n1, n2), ind)
                    kind = "failure_pattern" if failures[n1.id] else "redundant"
                    reason = (
                        "Patrón de fallo repetido; conservar como lección aprendida"
                        if kind == "failure_pattern"
                        else (
                            "Fuentes independientes verificadas; candidato a fusión"
                            if promotable
                            else "Inferencias o fuente única; no autoverificar"
                        )
                    )
                    proposals.append(ConsolidationProposal(
                        kind=kind,
                        ids=pair,
                        scope=s1 or "",
                        independent_sources=ind,
                        similarity=round(sim, 4),
                        promotable=promotable,
                        recommended_validation=rec_val,
                        reason=reason,
                    ))
        if len(cluster) >= 2 and not (visited_episodic & {c.id for c in cluster}):
            ids = tuple(sorted(c.id for c in cluster))
            visited_episodic.update(ids)
            ind = _source_count(cluster, anchor_digests)
            promotable, rec_val = _validation_recommendation(cluster, ind)
            kind = "failure_pattern" if failures[n1.id] else "episodic_cluster"
            reason = (
                "Episodios de fallo recurrentes; revisar antes de consolidar"
                if kind == "failure_pattern"
                else (
                    "Episodios con fuentes independientes; candidato a hecho L2"
                    if promotable
                    else "Episodios inferidos o de una sola fuente; prohibida la autoverificación"
                )
            )
            sims = [
                _jaccard(term_sets[cluster[0].id], term_sets[other.id])
                for other in cluster[1:]
            ]
            proposals.append(ConsolidationProposal(
                kind=kind,
                ids=ids,
                scope=scopes[n1.id],
                independent_sources=ind,
                similarity=round(min(sims), 4) if sims else 1.0,
                promotable=promotable,
                recommended_validation=rec_val,
                reason=reason,
            ))

    priority = {
        "contradiction": 0,
        "failure_pattern": 1,
        "episodic_cluster": 2,
        "redundant": 3,
        "scope_exception": 4,
    }
    proposals.sort(key=lambda p: (priority.get(p.kind, 9), -p.independent_sources, -p.similarity, p.ids))
    return proposals[:max_items]
