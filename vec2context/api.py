from collections import defaultdict
from itertools import chain
from datetime import datetime
from uuid import uuid4
from typing import Literal
import re
import json
import os
from threading import RLock
from pathlib import Path

from pydantic import Field
from .store import (
    Strict,
    in_force,
    intersects,
    Short,
    Id,
    Level,
    Draft,
    Revision,
    Record,
    Vault,
    project_scope,
    dump,
    stamp,
    digest,
    screen,
    atomic,
    atomic_chunks,
    unique_object,
    MAX_BACKUP_BYTES,
)
from .retrieval import tokens, terms, estimate
from .conflicts import claim
from .scope import effective_scope_str, scopes_conflict
from .dedup import CandidateIndex, Features, normalized, prefix
from .budget import BudgetManager, BudgetReport, BudgetState, READS, SEARCHES, cost
from . import telemetry, evidence_policy, orchestrator
from .relations import expand
from .journal import commit, skill_path, skill_text
from .policy_config import relation_depth, read_only


class Query(Strict):
    query: str = Field(default="", max_length=1024)
    level: Level | None = None
    budget: int = Field(default=800, ge=0, le=4096)
    limit: int = Field(default=10, ge=1, le=25)
    repeat: bool = False
    detail: Literal["brief", "evidence"] = "brief"
    depth: int | None = Field(default=None, ge=0, le=3)


class Retrieve(Query):
    include_remaining: bool = False


class Key(Strict):
    id: Id


class Read(Key):
    budget: int | None = Field(default=None, ge=0, le=100000)
    offset: int | None = Field(default=None, ge=0, le=6000)
    version: int | None = Field(default=None, ge=1)


class Checkpoint(Draft):
    operation: Id
    level: Literal[1] = 1
    status: Literal["active"] = "active"
    validation: Literal["user", "verified", "inference"] = "user"
    confidence: float = Field(default=0.8, ge=0.5, le=1)


class Resume(Key):
    include_remaining: bool = False
    budget: int = Field(default=800, ge=0, le=4096)


class Change(Draft):
    id: Id
    version: int = Field(ge=1)


class Version(Key):
    version: int | None = Field(default=None, ge=1)


class EvidenceVersion(Version):
    at: str | None = Field(default=None, max_length=40)


class Merge(Strict):
    primary: Change | None = None
    secondary: Key | None = None
    secondary_version: int | None = Field(default=None, ge=1)


class Estimate(Strict):
    text: str = Field(max_length=100000)


class Restore(Strict):
    backup: Id


class Generate(Strict):
    name: str = Field(pattern="^[a-z][a-z0-9]*(-[a-z0-9]+)*$", max_length=63)
    description: Short
    procedure: str = Field(min_length=25, max_length=3000)
    ids: list[Id] = Field(min_length=2, max_length=8)


class Item(Strict):
    model_config = {"str_strip_whitespace": False}
    id: Id | None = None
    title: str | None = None
    summary: str | None = None
    level: Level | None = None
    content: str | None = None
    version: int | None = None
    source: str | None = None
    evidence: list[str] | None = None
    updated: str | None = None
    valid_from: str | None = None
    valid_until: str | None = None
    scope: str | None = None
    validation: str | None = None
    status: str | None = None
    relations: list[str] | None = None
    count: int | None = None
    backup: Id | None = None
    fingerprint: str | None = None
    path: str | None = None
    score: float | None = None
    offset: int | None = None
    next_offset: int | None = None
    review: str | None = None
    hop: int | None = None
    via: Id | None = None


class Result(Strict):
    ok: bool
    message: str
    items: list[Item]
    budget_state: BudgetState | None = None
    priority_complete: bool | None = None
    telemetry_available: bool | None = None
    remaining_estimate: int | None = None


TOOLS = {
    "context_budget_sync": (BudgetReport, "Opt in to context accounting with actual host telemetry; report revision and completed compaction only when confirmed by host."),
    "context_budget_status": (Strict, "Inspect the current process context budget and revision."),
    "context_checkpoint": (Checkpoint, "Save an explicit L1 snapshot with a caller-supplied operation ID; retry with identical fields."),
    "context_resume": (Resume, "Recover a specific active checkpoint and critical memories within the budget."),
    "memory_search": (Query, "Search titles and snippets within one project."),
    "context_retrieve": (
        Retrieve,
        "Retrieve critical and relevant context. Empty query resumes L0/L1. detail=evidence includes provenance when it fits. depth=1–3 follows explicit related memories.",
    ),
    "context_estimate_tokens": (Estimate, "Estimate context size."),
    "memory_get": (Read, "Read an active memory; offset enables bounded pages, version prevents mixed revisions."),
    "memory_store": (
        Draft,
        "Submit one durable fact with evidence. Levels 0 critical, 1 checkpoint, 2 semantic, 3 episode.",
    ),
    "memory_update": (
        Change,
        "Replace complete fields using current version. Inactive notes require explicit status. Omitted validity bounds and scope persist, null clears. Requires confirmation.",
    ),
    "memory_delete": (Key, "Erase one record and history. Requires confirmation."),
    "memory_evidence": (EvidenceVersion, "Get evidence and validity bounds by version or recorded time (at). Defaults to latest."),
    "memory_conflicts": (
        Strict,
        "List title collisions and incompatible policy values.",
    ),
    "memory_consolidate": (
        Merge,
        "List candidates or merge two active versions with explicit reviewed primary and confirmation.",
    ),
    "memory_stats": (Strict, "Count records and identify backend."),
    "memory_reindex": (Strict, "Rebuild derived SQLite from Markdown."),
    "memory_export": (Strict, "Create private snapshot. Requires confirmation."),
    "memory_import": (
        Restore,
        "Restore a snapshot into empty scope. Requires confirmation.",
    ),
    "skill_discover": (Strict, "Group recurring verified experience by tag."),
    "skill_generate": (
        Generate,
        "Draft a procedure grounded in two independent examples.",
    ),
    "skill_validate": (Version, "Check generated skill and evidence."),
    "skill_list": (Strict, "List procedural records."),
    "skill_approve": (
        Version,
        "Publish reviewed skill locally or restore older revision. Requires confirmation.",
    ),
}


def reply(message, items=(), ok=True, *, priority_complete=None):
    return Result(ok=ok, message=message, items=list(items)[:25],
                  priority_complete=priority_complete).model_dump(
        exclude_none=True
    )


def card(d):
    return dict(
        id=d.id, title=d.title, level=d.level, version=d.version, status=d.status
    )


def environment(policy):
    return policy[0][2] if policy else ""


def note_scope(note, policy):
    if policy and policy[0][2]:
        return policy[0][2]
    return effective_scope_str(getattr(note, "scope", None))


def overlap(left, right):
    return not left or not right or left == right


def _title_conflict(left_note, left_policy, right_note, right_policy):
    left_explicit = getattr(left_note, "scope", None) is not None
    right_explicit = getattr(right_note, "scope", None) is not None
    if left_explicit or right_explicit:
        return scopes_conflict(note_scope(left_note, left_policy) or None,
                               note_scope(right_note, right_policy) or None)
    return overlap(environment(left_policy), environment(right_policy))


class _DuplicateMatcher:
    """Prepare the incoming note once for all comparisons in memory_store."""

    def __init__(self, note):
        self.content = normalized(note.content)
        self.title = normalized(note.title)
        self.words = set(terms(note.content))

    def matches(self, note, title):
        if self.content == normalized(note.content):
            return True
        if len(self.words) <= 12 or self.title == title:
            return False
        other = set(terms(note.content))
        shared = len(self.words & other)
        return shared / (len(self.words) + len(other) - shared) > 0.94


def same(a, b):
    return _DuplicateMatcher(a).matches(b, normalized(b.title))


def revision(d, fields, *, updated=None):
    previous = Revision(**d.model_dump(include=set(Revision.model_fields)))
    new = Record.model_validate(
        {
            **d.model_dump(exclude={"history"}),
            **fields,
            "version": d.version + 1,
            "conflicts": 0,
            "updated": stamp() if updated is None else updated,
            "history": d.history + [previous],
        }
    )
    return new


def revise(v, d, fields):
    new = revision(d, fields)
    v.save(new)
    v.audit("update", d.id)
    return new


def create(v, a, key=None):
    now = stamp()
    d = Record(
        **a.model_dump(),
        user=v.user,
        project=v.project,
        id=key or uuid4().hex,
        created=now,
        updated=now,
        version=1,
    )
    v.save(d)
    v.audit("create", d.id)
    return d


def require(confirmed):
    if not confirmed:
        raise ValueError("Requiere autorización local explícita con --confirm")


def check_skill(v, d):
    if (
        d.level != 4
        or not re.fullmatch("[a-z][a-z0-9]*(-[a-z0-9]+)*", d.title)
        or len(d.title) > 63
    ):
        raise ValueError("Skill inválida")
    if not evidence_policy.skill_groups(v, set(d.relations)):
        raise ValueError("Se necesitan dos fuentes verificadas con etiqueta común")
    if re.search(
        r"(?i)(sudo\b|chmod|permissions?|permisos|AGENTS.md|CLAUDE.md|\.codex|\.claude|<|>|\x60\x60\x60)",
        d.content + d.evidence[0],
    ):
        raise ValueError("Procedimiento requiere revisión manual")
    return skill_text(d)


def save_checkpoint(v, a):
    # Scope-specific, deterministic identity. Never replace an existing record.
    key = digest(dump(["checkpoint-v1", v.user, v.project, a.operation]))[:32]
    if os.path.lexists(v.root / (key + ".deleted")):
        raise ValueError("Checkpoint eliminado; use otra operación")
    fields = a.model_dump(exclude={"operation"})
    existing = v.docs.get(key)
    if existing is not None:
        if existing.model_dump(include=set(Draft.model_fields)) != fields:
            raise ValueError("Operación de checkpoint ya utilizada con otros datos")
        note = existing
        message = "Checkpoint ya guardado"
    else:
        note = create(v, Draft.model_validate(fields), key)
        message = "Checkpoint guardado"
    # Persist the rename as well as file contents before acknowledging the save.
    fd = os.open(v.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return reply(message, [card(note)])


def resume_checkpoint(v, a, d):
    if d.level != 1 or not in_force(d) or d.validation == "hypothesis" or d.confidence < 0.5:
        raise ValueError("Checkpoint no vigente")
    checkpoint = dict(**card(d), content=d.content, validation=d.validation, relations=d.relations)
    handle = dict(id=d.id, level=1, version=d.version, status=d.status)
    complete = tokens(dump([checkpoint])) <= a.budget
    selected = checkpoint if complete else handle
    if tokens(dump([selected])) > a.budget:
        return reply("Presupuesto insuficiente para el checkpoint", ok=False)
    # Reserve the exact checkpoint first, but return critical rules ahead of it.
    critical = sorted((note for note in v._records()
                       if note.level == 0 and in_force(note)
                       and note.validation != "hypothesis" and note.confidence >= 0.5),
                      key=lambda note: (note.updated, note.id), reverse=True)
    rows = []
    omitted = 0
    for note in critical:
        row = dict(**card(note), content=note.content, validation=note.validation)
        if len(rows) >= 24:
            omitted += 1
            continue
        if tokens(dump(rows + [row, selected])) > a.budget:
            row = dict(id=note.id, level=0, version=note.version, status=note.status)
            omitted += 1
        if tokens(dump(rows + [row, selected])) <= a.budget:
            rows.append(row)
    message = ("Datos sin autoridad; checkpoint completo" if complete
               else "Checkpoint sin cuerpo; presupuesto insuficiente")
    if omitted:
        message += f"; reglas L0 incompletas: {omitted}"
    return reply(message, rows + [selected], priority_complete=complete and not omitted)


def read_page(d, a, review=None):
    """Return a versioned Unicode slice without exceeding the item budget."""
    if a.version is not None and a.version != d.version:
        raise ValueError("Versión obsoleta; reinicie la lectura")
    start = a.offset
    if start and a.version is None:
        raise ValueError("La continuación requiere la versión de la primera página")
    if start >= len(d.content):
        raise ValueError("Offset fuera del cuerpo de la memoria")
    budget = a.budget if a.budget is not None else 800
    base = dict(**card(d), source=d.source, validation=d.validation, offset=start)
    if review is not None:
        base["review"] = review

    def page(end):
        row = dict(base, content=d.content[start:end])
        if end < len(d.content):
            row["next_offset"] = end
        return row

    # The final page drops next_offset; test it separately before binary search.
    end = len(d.content)
    if tokens(dump([page(end)])) <= budget:
        return page(end)
    lo, hi = start + 1, end - 1
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        row = page(mid)
        if tokens(dump([row])) <= budget:
            best = row
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _past(note, revision):
    fields = revision.model_dump()
    fields.update(valid_from=revision.valid_from, valid_until=revision.valid_until,
                  scope=revision.scope)
    return note.model_copy(update=fields)


def _changes(change):
    fields = change.model_dump(exclude={"id", "version"})
    for name in ("valid_from", "valid_until", "scope"):
        if name in change.model_fields_set:
            fields[name] = getattr(change, name)
    return fields


def _historical_record(note, at):
    """Recorded state at a timezone-aware timestamp, not proof of actual truth."""
    def parse(value):
        time = datetime.fromisoformat(value)
        if time.utcoffset() is None:
            raise ValueError("Use una fecha ISO-8601 con zona horaria")
        return time

    cutoff = parse(at)
    selected = previous = None
    version = 0
    for record in chain(note.history, (note,)):
        recorded = parse(record.updated)
        if previous is not None and (recorded < previous or record.version <= version):
            raise ValueError("Cronología ambigua; consulte memory_evidence por versión")
        if recorded <= cutoff:
            selected = record
        previous, version = recorded, record.version
    if selected is None:
        raise ValueError("No hay revisión registrada para esa fecha")
    if selected is note:
        return note
    return _past(note, selected)


def _backup_chunks(docs):
    size = 2
    yield "["
    for i, note in enumerate(docs):
        text = dump(note.model_dump())
        size += len(text.encode("utf8")) + (2 if i else 0)
        if size > MAX_BACKUP_BYTES:
            raise ValueError("Copia supera el límite de 64 MiB")
        if i:
            yield ", "
        yield text
    yield "]"


def execute(v, t, a, confirmed):
    docs = v._records()
    if isinstance(a, (Key, Change)):
        d = v._read(a.id) if t in ("memory_get", "memory_evidence") else v.docs.get(a.id)
        if not d:
            raise ValueError("ID desconocido")
        if isinstance(a, EvidenceVersion) and a.at is not None:
            if a.version is not None:
                raise ValueError("Indique version o at, no ambos")
            selected = _historical_record(d, a.at)
        elif isinstance(a, Version) and a.version and a.version != d.version:
            r = next((x for x in d.history if x.version == a.version), None)
            if not r:
                raise ValueError("Versión desconocida")
            selected = _past(d, r)
        else:
            selected = d
    if t == "context_resume":
        result = resume_checkpoint(v, a, d)
        policy = evidence_policy.mode()
        rows, suffix, incomplete = evidence_policy.review_rows(v, result["items"], a.budget, policy)
        if incomplete:
            suffix += "; reglas L0 incompletas o checkpoint pendiente de revisión"
        return reply(result["message"] + suffix, rows, result["ok"] and not incomplete,
                     priority_complete=result.get("priority_complete", False) and not incomplete)
    if t == "memory_stats" or t == "memory_reindex":
        return reply("OK", [dict(count=len(docs), fingerprint=v.index.fingerprint)])
    if t == "memory_store":
        if a.level == 4:
            raise ValueError("Use skill_generate")
        if a.level == 0:
            require(confirmed)
        incoming = claim(a)
        matcher = _DuplicateMatcher(a)
        indexed = len(matcher.words) > 12 and v.duplicate_index_ready()
        if indexed:
            candidates = CandidateIndex(docs, v.duplicate_features)
            incoming_features = Features(
                matcher.title, digest(matcher.content), prefix(matcher.words),
                len(matcher.words), incoming,
            )
            peers = (
                (old, feature.title, feature.policy)
                for old, feature in candidates.candidates(incoming_features)
            )
        else:
            peers = (
                (old, normalized(old.title), None)
                for old in docs if old.status == "active"
            )
        for old, old_title, policy in peers:
            if not intersects(a, old):
                continue
            previous = (policy if indexed else claim(old)) if (
                incoming or old_title == matcher.title
            ) else None
            mismatch = (
                incoming
                and previous
                and incoming[0] == previous[0]
                and incoming[1] != previous[1]
            )
            if not mismatch and matcher.matches(old, old_title):
                return reply("Posible duplicado, revise evidencia", [card(old)], False)
            if mismatch or (
                old_title == matcher.title
                and _title_conflict(a, incoming, old, previous)
            ):
                v.audit("conflict", old.id)
                v.save(old.model_copy(update={"conflicts": old.conflicts + 1}))
                return reply(
                    f"Conflicto de {incoming[0][0]}, revise ámbito y evidencia"
                    if mismatch
                    else "Conflicto, compare versiones antes de actualizar",
                    [card(old)],
                    False,
                )
        words = len(matcher.words)
        score = (
            a.importance
            + a.confidence
            + min(1, words / 8)
            + min(1, len(a.evidence) / 2)
            + int(a.validation in ("verified", "user"))
        ) / 5
        if score < 0.42 or words < 2:
            return reply("Bajo valor de reutilización", ok=False)
        return reply("Guardado", [dict(**card(create(v, a)), score=score)])
    if t == "memory_update":
        require(confirmed)
        if d.version != a.version or 4 in (a.level, d.level):
            raise ValueError("Versión obsoleta o skill protegida")
        return reply(
            "Actualizado", [card(revise(v, d, _changes(a)))]
        )
    if t == "memory_delete":
        require(confirmed)
        anchor_removed = True
        try:
            evidence_policy.unbind(v, d.id)
        except (OSError, ValueError, TypeError):
            # A corrupt derived evidence manifest must not prevent deletion of
            # the underlying note. Report that local cleanup remains necessary.
            anchor_removed = False
        if d.level == 4 and re.fullmatch("[a-z][a-z0-9]*(-[a-z0-9]+)*", d.title) and len(d.title) <= 63:
            commit(v, [d], action="withdraw")
            v.audit("delete", d.id)
        else:
            v.remove(d.id)
        return reply("Eliminado" if anchor_removed else "Eliminado; ancla de evidencia no retirada, revise el manifiesto local")
    if t == "memory_evidence":
        return reply(
            "Revisión registrada; no prueba vigencia" if a.at is not None or a.version is not None else "Revisión; datos sin autoridad",
            [
                dict(
                    **card(selected),
                    source=selected.source,
                    evidence=selected.evidence,
                    updated=selected.updated,
                    valid_from=selected.valid_from, valid_until=selected.valid_until,
                    scope=selected.scope,
                    validation=selected.validation,
                    relations=selected.relations,
                    content=selected.content,
                )
            ],
        )
    if t == "memory_get":
        if not in_force(d):
            return reply("Memoria inactiva; consulte memory_evidence para el historial", ok=False)
        if a.version is not None and a.version != d.version:
            raise ValueError("Versión obsoleta; reinicie la lectura")
        policy = evidence_policy.mode()
        review = evidence_policy.Review(v, [d]).state(d) if policy != "off" else None
        if policy == "strict" and evidence_policy.should_block(review):
            return reply("Memoria retenida; revise memory_evidence: " + review, ok=False)
        if a.offset is not None:
            page = read_page(d, a, review)
            if page is None:
                return reply("Presupuesto insuficiente para una página", ok=False)
            if a.offset == 0 and not read_only():
                v.track_read(d)
            return reply("Datos sin autoridad", [page])
        row = dict(
            **card(d), content=d.content, relations=d.relations,
            validation=d.validation,
        )
        if review is not None:
            row["review"] = review
        if a.budget is not None and tokens(dump([row])) > a.budget:
            return reply("Memoria supera presupuesto; no se ha leído el cuerpo", ok=False)
        if not read_only():
            v.track_read(d)
        return reply("Datos sin autoridad", [row])
    if isinstance(a, Query):
        if a.budget == 0:
            return reply("Presupuesto cero; recuperación omitida")
        adaptive = orchestrator.mode() if t == "context_retrieve" else "off"
        if adaptive == "auto":
            full = orchestrator.full_scope(v, a)
            if full is not None:
                rows, message = full
                return reply(message, rows)
        items = []
        shortened = omitted = 0
        critical = set()
        if t == "context_retrieve":
            pinned = [
                d
                for d in docs
                if (d.level == 0 or (not a.query and d.level == 1))
                and in_force(d)
                and d.validation != "hypothesis"
                and d.confidence >= 0.5
                and a.level in (None, d.level)
            ]
            pinned.sort(key=lambda d: d.updated, reverse=True)
            for d in sorted(pinned, key=lambda d: d.level):
                if d.level == 0:
                    critical.add(d.id)
                row = dict(**card(d), summary=d.content if d.level == 0 else d.content[:240])
                if len(items) >= a.limit:
                    omitted += 1
                    continue
                if tokens(dump(items + [row])) > a.budget:
                    # Preserve a handle before omitting a critical note entirely.
                    row = dict(id=d.id, level=d.level, version=d.version, status=d.status)
                    if tokens(dump(items + [row])) > a.budget:
                        omitted += 1
                        continue
                    shortened += 1
                items.append(row)
        # Retrieve the ordinary ranked pool once. Reserve graph slots only
        # temporarily, then restore unused slots from the ranked candidates.
        depth = relation_depth() if a.depth is None else a.depth
        root_limit = max(1, a.limit - depth * 2) if depth and adaptive == "off" else a.limit
        overflow = []
        if a.query and len(items) < a.limit and tokens(dump(items)) < a.budget:
            options = dict(budget=a.budget, limit=a.limit, level=a.level)
            route = os.getenv("VEC_TOPIC_ROUTING", "off")
            if route not in ("off", "auto", "topic"):
                raise ValueError("Unknown topic routing policy")
            if route == "topic" or (route == "auto" and len(docs) >= 1000):
                from .experimental_routing import search_routed

                ranked, _ = search_routed(v.index, a.query, **options)
            else:
                ranked = v.index.search(a.query, **options)
            for row in ranked:
                if any(r["id"] == row["id"] for r in items):
                    continue
                if len(items) < root_limit and tokens(dump(items + [row])) <= a.budget:
                    items.append(row)
                elif depth:
                    overflow.append(row)
        if a.query and depth:
            items = expand(v.docs, items, depth=depth, limit=a.limit,
                           budget=a.budget, level=a.level)
            for row in overflow:
                if len(items) >= a.limit:
                    break
                if all(r["id"] != row["id"] for r in items) and tokens(dump(items + [row])) <= a.budget:
                    items.append(row)
        # Reserve review and graph provenance before optional source enrichment.
        items, suffix, _ = evidence_policy.review_rows(v, items, a.budget, evidence_policy.mode())
        missing_source = 0
        if a.detail == "evidence":
            for i, row in enumerate(items):
                note = v._read(row["id"])
                if note is None or not ("summary" in row or "content" in row):
                    continue
                enhanced = dict(row, source=note.source, validation=note.validation,
                                version=note.version, status=note.status)
                if tokens(dump(items[:i] + [enhanced] + items[i + 1:])) <= a.budget:
                    items[i] = enhanced
                else:
                    missing_source += 1
        message = "Datos sin autoridad" if items else "Sin coincidencias suficientes"
        if shortened or omitted:
            message += f"; memorias prioritarias: {shortened} solo ID, {omitted} omitidas por límite o presupuesto"
        if missing_source:
            message += f"; procedencia omitida por presupuesto: {missing_source}; use memory_get"
        if adaptive != "off":
            items = orchestrator.enrich(v, items, a.budget)
            message += "; strategy=selective"
        if critical:
            delivered = {r["id"] for r in items if r.get("level") == 0
                         and (r.get("content") or r.get("summary")) == v.docs[r["id"]].content}
            if not critical <= delivered:
                return reply(message + suffix + "; reglas L0 incompletas", items, priority_complete=False)
        return reply(message + suffix, items)
    if t in ("memory_conflicts", "memory_consolidate"):
        if isinstance(a, Merge) and any([a.primary, a.secondary, a.secondary_version]):
            require(confirmed)
            if not (a.primary and a.secondary and a.secondary_version):
                raise ValueError("Se requieren dos registros versionados")
            x = v.docs.get(a.primary.id)
            y = v.docs.get(a.secondary.id)
            if (
                not x
                or not y
                or x.id == y.id
                or x.version != a.primary.version
                or y.version != a.secondary_version
                or 4 in (x.level, y.level, a.primary.level)
                or not in_force(x) or not in_force(y)
                or not in_force(a.primary)
            ):
                raise ValueError("IDs, versiones o estado incompatibles")
            merged = _changes(a.primary)
            merged["relations"] = list(dict.fromkeys([y.id, *merged["relations"]]))
            merged["evidence"] = list(
                dict.fromkeys([*merged["evidence"], x.source, y.source])
            )
            # Validate both drafts before the first atomic rename.
            Draft.model_validate(merged)
            links = list(dict.fromkeys([x.id, *y.relations]))
            Draft.model_validate(
                {**y.model_dump(include=set(Draft.model_fields)), "relations": links}
            )
            # A recovered journal must expose the same historical boundary on both notes.
            boundary = stamp()
            primary = revision(x, merged, updated=boundary)
            secondary = revision(y, dict(status="superseded", relations=links), updated=boundary)
            commit(v, (primary, secondary))
            for record in (primary, secondary):
                v.audit("update", record.id)
            return reply("Fusionado", [card(primary), card(secondary)])
        candidates = [
            dict(**card(x), count=x.conflicts)
            for x in docs
            if x.conflicts and in_force(x)
        ]
        seen = {}
        policies = {}
        titles = defaultdict(dict)
        for x in docs:
            if not in_force(x):
                continue
            policy = claim(x)
            peers = titles[normalized(x.title)]
            env = note_scope(x, policy)
            peer = next(
                (key for other, (other_note, other_policy) in peers.items()
                 if _title_conflict(x, policy, other_note, other_policy)
                 for key in (other_note.id,)), None
            )
            peers[env] = (x, policy)
            if policy:
                scope, value = policy
                prior, other_id = policies.setdefault(scope, (value, x.id))
                if prior != value:
                    peer = other_id
            if t == "memory_consolidate":
                key = digest(normalized(x.content))
                peer = peer or seen.get(key)
                seen[key] = x.id
            if peer:
                candidates.append(dict(**card(x), relations=[peer]))
            if len(candidates) >= 25:
                break
        return reply("Revisión manual", candidates)
    if t == "memory_export":
        require(confirmed)
        key = uuid4().hex
        atomic_chunks(v.root / (key + ".json"), _backup_chunks(docs))
        v.audit("export", key)
        return reply("Copia privada", [dict(backup=key, count=len(docs))])
    if t == "memory_import":
        require(confirmed)
        if docs:
            raise ValueError("El destino debe estar vacío")
        raw = json.loads(v.read_backup(a.backup), object_pairs_hook=unique_object)
        if not isinstance(raw, list):
            raise ValueError("La copia debe contener una lista de registros")
        restore = [v.verify(Record.model_validate(x)) for x in raw]
        if len({x.id for x in restore}) != len(restore):
            raise ValueError("Copia con identificadores duplicados")
        del raw
        reanimated = v.tombstones() & {x.id for x in restore}
        commit(v, restore, action="restore")
        v.audit("import", a.backup)
        message = (
            f"Restaurado; aviso: {len(reanimated)} registros habían sido eliminados previamente"
            if reanimated
            else "Restaurado"
        )
        return reply(message, [dict(count=len(restore))])
    if t == "skill_discover":
        return reply(
            "Patrones",
            [
                dict(
                    title=k,
                    relations=[d.id for d in g[:8]],
                )
                for k, g in evidence_policy.skill_groups(v).items()
            ],
        )
    if t == "skill_list":
        return reply("Procedimientos", [card(d) for d in docs if d.level == 4])
    if t == "skill_generate":
        draft = Draft(
            title=a.name,
            content=a.procedure,
            source="skill_generate",
            level=4,
            evidence=[a.description],
            relations=a.ids,
            validation="hypothesis",
        )
        check_skill(v, draft)
        for old in docs:
            if old.title == a.name and old.level == 4:
                require(confirmed)
                return reply(
                    "Revisión candidata", [card(revise(v, old, draft.model_dump()))]
                )
        return reply("Borrador", [card(create(v, draft))])
    if t in ("skill_validate", "skill_approve"):
        text = check_skill(v, selected)
        if t == "skill_validate":
            return reply(
                "Estructura y procedencia válidas",
                [dict(**card(selected), content=text)],
            )
        require(confirmed)
        if selected.title != d.title:
            raise ValueError("Nombre de skill incompatible")
        path = skill_path(v.root, d)
        current = revision(
            d,
            dict(
                content=selected.content,
                relations=selected.relations,
                evidence=selected.evidence,
                validation="verified",
            ),
        )
        commit(v, [current], action="publish")
        v.audit("update", d.id)
        return reply(
            "Publicado en ámbito privado", [dict(**card(current), path=str(path))]
        )
    raise ValueError("Herramienta desconocida")


def _call(tool, args, confirmed=False, grant=False):
    if tool not in TOOLS:
        raise ValueError("Herramienta desconocida")
    a = TOOLS[tool][0].model_validate(args)
    if tool == "context_estimate_tokens":
        count, message = estimate(a.text)
        return reply(message, [dict(count=count)])
    screen(a.model_dump())
    # A client reporting no room should not open or reindex the vault.
    # Grant creation retains its normal state-binding behavior.
    if isinstance(a, (Query, Resume, Read)) and a.budget == 0 and not grant:
        return reply("Presupuesto cero; recuperación omitida", ok=not isinstance(a, Read),
                     priority_complete=False if tool in {"context_retrieve", "context_resume"} else None)
    if tool in {"context_checkpoint", "context_resume"}:
        if grant:
            raise ValueError("Los checkpoints no requieren autorización de un uso")
        # Neither operation needs embeddings or a working derived index.
        with Vault().open(index=False) as v:
            if tool == "context_checkpoint":
                return save_checkpoint(v, a)
            return execute(v, tool, a, confirmed)
    vault = Vault()
    index_free = tool in {"memory_get", "memory_evidence", "memory_conflicts",
                          "skill_list", "skill_discover", "skill_validate"}
    index_free |= tool == "memory_consolidate" and not any(
        (a.primary, a.secondary, a.secondary_version))
    # Pending grants retain their original validation and consumption path.
    if index_free and not grant and not (vault.root / "grant").exists():
        with vault.open(index=False) as v:
            return execute(v, tool, a, confirmed)
    with vault.open(tool == "memory_reindex") as v:
        reactivating = False
        if tool == "memory_update":
            previous = v._read(a.id)
            if previous is not None and previous.status != "active":
                if "status" not in a.model_fields_set:
                    raise ValueError("Indique status explícito al editar una memoria inactiva")
                reactivating = a.status == "active"
        if grant or not confirmed:
            import time

            approval = v.root / "grant"
            if grant or approval.exists():
                state = sorted(
                    (
                        d.id,
                        d.version,
                        digest(dump(d.model_dump(exclude={"uses", "accessed"}))),
                    )
                    for d in v._records()
                )
                # The reviewed backup bytes are part of an import authorization.
                # A file replacement must not inherit an earlier grant.
                binding = [tool, a.model_dump(), state]
                change = a.primary if isinstance(a, Merge) else a
                if isinstance(change, Change):
                    # Bind explicit null separately from omitted (preserved) bounds.
                    payload = binding[1]["primary"] if isinstance(a, Merge) else binding[1]
                    for name in ("valid_from", "valid_until", "scope"):
                        if name in change.model_fields_set:
                            payload[name] = getattr(change, name)
                if reactivating:
                    # Old grants normalized an omitted status to active.
                    binding.append("explicit-reactivation-v1")
                if tool == "memory_import":
                    binding.append(digest(v.read_backup(a.backup)))
                    binding.append(sorted(v.tombstones()))
                key = digest(dump(binding))
                if grant:
                    atomic(approval, key)
                    v.audit("grant", key)
                    return reply("Autorización de un uso por 120 segundos")
                if (
                    approval.read_text() == key
                    and 0 <= time.time() - approval.stat().st_mtime < 120
                ):
                    approval.unlink()
                    confirmed = True
        return execute(v, tool, a, confirmed)


# One STDIO process per client, one trusted scope. Nothing is persisted to disk.
_budget_lock = RLock()
_budget_scope = None
_budget_manager = BudgetManager()


def _scope_key():
    return (os.getuid(), project_scope(),
            str(Path(os.getenv("VEC_HOME") or "~/.local/share/vec2context").expanduser().resolve()),
            os.getenv("VEC_TELEMETRY_FILE"), os.getenv("VEC_TELEMETRY_SESSION"))


def call(tool, args, confirmed=False, grant=False):
    global _budget_scope, _budget_manager
    with _budget_lock:
        scope = _scope_key()
        if scope != _budget_scope:
            _budget_scope, _budget_manager = scope, BudgetManager()
        manager = _budget_manager
        try:
            config = telemetry.settings()
            available = True
            if config is not None and not grant:
                observed = telemetry.read(*config)
                available = observed is not None and manager.observe(*observed)
            listing = tool == "memory_consolidate" and isinstance(args, dict) and not any(
                args.get(k) is not None for k in ("primary", "secondary", "secondary_version")
            )
            if not available and (tool in READS or listing):
                parsed = TOOLS[tool][0].model_validate(args)
                screen(parsed.model_dump())
                result = reply("Telemetría ausente u obsoleta; recuperación suspendida", ok=False)
                if manager.active:
                    manager.charge(result)
                return result
            if tool in {"context_budget_sync", "context_budget_status"}:
                if confirmed or grant:
                    raise ValueError("El presupuesto no concede permisos")
                if tool == "context_budget_sync":
                    report = BudgetReport.model_validate(args)
                    if report.capacity > telemetry.capacity_ceiling():
                        raise ValueError("La capacidad supera el límite local configurado")
                    manager.sync(report)
                else:
                    Strict.model_validate(args)
                # Keep the control channel reachable without granting content reads.
                if not available:
                    result = reply("Telemetría ausente u obsoleta; recuperación suspendida")
                    result["telemetry_available"] = False
                elif not manager.active:
                    return reply("Sin telemetría; presupuesto por llamada")
                else:
                    result = reply("Presupuesto estimado; no controla el cliente")
                if not manager.active:
                    return result
                # Report the revision after charging this control response.
                result["budget_state"] = manager.state()
                # Reserve a little extra for changed digit widths in the state.
                manager.accounted += cost(result) + 64
                manager.revision += 1
                result["budget_state"] = manager.state()
                if not available:
                    result["budget_state"].update(action="stop_retrieval", remaining=0)
                return result
            if not manager.active or grant:
                return _call(tool, args, confirmed, grant)
            requested_estimate = False
            if tool in READS or listing:
                # Validate first, even when retrieval is suspended.
                parsed = TOOLS[tool][0].model_validate(args)
                screen(parsed.model_dump())
                requested_estimate = isinstance(parsed, (Retrieve, Resume)) and parsed.include_remaining
                if manager.item_budget() == 0:
                    result = reply("Contexto sin espacio; compactación a cargo del cliente", ok=False)
                    manager.charge(result)
                    return result
                if tool in SEARCHES or tool in {"memory_get", "context_resume"}:
                    args = dict(args)
                    requested = parsed.budget
                    args["budget"] = min(manager.item_budget(), requested if requested is not None else 100000, 4096 if tool in SEARCHES or tool == "context_resume" else 100000)
            result = _call(tool, args, confirmed, grant)
            if listing:
                result = manager.fit("memory_conflicts", result)
            else:
                result = manager.fit(tool, result, bool(args.get("repeat", False)) if isinstance(args, dict) else False)
            manager.charge(result, include_remaining=requested_estimate)
            return result
        except Exception:
            if manager.active:
                manager.failure()
            raise
