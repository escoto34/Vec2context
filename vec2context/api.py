from collections import defaultdict
from uuid import uuid4
import re
import json

from pydantic import Field
from .store import (
    Strict,
    Short,
    Id,
    Level,
    Draft,
    Revision,
    Record,
    Vault,
    dump,
    stamp,
    digest,
    screen,
    atomic,
)
from .retrieval import tokens, terms
from .conflicts import claim


class Query(Strict):
    query: str = Field(default="", max_length=1024)
    level: Level | None = None
    budget: int = Field(default=800, ge=64, le=4096)
    limit: int = Field(default=10, ge=1, le=25)


class Key(Strict):
    id: Id


class Change(Draft):
    id: Id
    version: int = Field(ge=1)


class Version(Key):
    version: int | None = Field(default=None, ge=1)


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
    validation: str | None = None
    status: str | None = None
    relations: list[str] | None = None
    count: int | None = None
    backup: Id | None = None
    fingerprint: str | None = None
    path: str | None = None
    score: float | None = None


class Result(Strict):
    ok: bool
    message: str
    items: list[Item]


TOOLS = {
    "memory_search": (Query, "Search titles and snippets within one project."),
    "context_retrieve": (
        Query,
        "Retrieve critical and relevant context. Empty query resumes L0/L1.",
    ),
    "context_estimate_tokens": (Estimate, "Estimate context size."),
    "memory_get": (Key, "Read one memory body."),
    "memory_store": (
        Draft,
        "Submit one durable fact with evidence. Levels 0 critical, 1 checkpoint, 2 semantic, 3 episode.",
    ),
    "memory_update": (
        Change,
        "Replace complete fields using current version. Requires confirmation.",
    ),
    "memory_delete": (Key, "Erase one record and history. Requires confirmation."),
    "memory_evidence": (Version, "Get evidence and revision, default latest."),
    "memory_conflicts": (
        Strict,
        "List title collisions and incompatible policy values.",
    ),
    "memory_consolidate": (
        Merge,
        "List candidates or merge two versions with explicit reviewed primary and confirmation.",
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


def reply(message, items=(), ok=True):
    return Result(ok=ok, message=message, items=list(items)[:25]).model_dump(
        exclude_none=True
    )


def card(d):
    return dict(
        id=d.id, title=d.title, level=d.level, version=d.version, status=d.status
    )


def normalized(s):
    return " ".join(s.casefold().split())


def environment(policy):
    return policy[0][2] if policy else ""


def overlap(left, right):
    return not left or not right or left == right


def same(a, b):
    x, y = set(terms(a.content)), set(terms(b.content))
    return normalized(a.content) == normalized(b.content) or (
        len(x) > 12
        and len(x & y) / len(x | y) > 0.94
        and normalized(a.title) != normalized(b.title)
    )


def groups(v):
    buckets = defaultdict(list)
    for d in v.docs.values():
        if (
            d.level in (2, 3)
            and d.validation == "verified"
            and d.status == "active"
            and d.confidence >= 0.7
        ):
            for tag in set(d.tags):
                buckets[tag].append(d)
    return {
        k: group for k, group in buckets.items() if len({x.source for x in group}) >= 2
    }


def revise(v, d, fields):
    previous = Revision(**d.model_dump(include=set(Revision.model_fields)))
    new = Record.model_validate(
        {
            **d.model_dump(),
            **fields,
            "version": d.version + 1,
            "conflicts": 0,
            "updated": stamp(),
            "history": d.history + [previous],
        }
    )
    v.save(new)
    v.audit("update", d.id)
    return new


def create(v, a):
    now = stamp()
    d = Record(
        **a.model_dump(),
        user=v.user,
        project=v.project,
        id=uuid4().hex,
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
    if not any(
        set(d.relations) <= {x.id for x in group}
        and len({x.source for x in group if x.id in d.relations}) >= 2
        for group in groups(v).values()
    ):
        raise ValueError("Se necesitan dos fuentes verificadas con etiqueta común")
    if re.search(
        r"(?i)(sudo\b|chmod|permissions?|permisos|AGENTS.md|CLAUDE.md|\.codex|\.claude|<|>|\x60\x60\x60)",
        d.content + d.evidence[0],
    ):
        raise ValueError("Procedimiento requiere revisión manual")
    return f"---\nname: {d.title}\ndescription: {dump(d.evidence[0])}\n---\n\n{d.content}\n"


def execute(v, t, a, confirmed):
    docs = list(v.docs.values())
    if isinstance(a, (Key, Change)):
        d = v.docs.get(a.id)
        if not d:
            raise ValueError("ID desconocido")
        if isinstance(a, Version) and a.version and a.version != d.version:
            r = next((x for x in d.history if x.version == a.version), None)
            if not r:
                raise ValueError("Versión desconocida")
            selected = d.model_copy(update=r.model_dump())
        else:
            selected = d
    if t == "memory_stats" or t == "memory_reindex":
        return reply("OK", [dict(count=len(docs), fingerprint=v.index.fingerprint)])
    if t == "memory_store":
        if a.level == 4:
            raise ValueError("Use skill_generate")
        if a.level == 0:
            require(confirmed)
        incoming = claim(a)
        for old in docs:
            if old.status != "active":
                continue
            previous = (
                claim(old)
                if incoming or normalized(old.title) == normalized(a.title)
                else None
            )
            mismatch = (
                incoming
                and previous
                and incoming[0] == previous[0]
                and incoming[1] != previous[1]
            )
            if not mismatch and same(a, old):
                return reply("Posible duplicado, revise evidencia", [card(old)], False)
            if mismatch or (
                normalized(a.title) == normalized(old.title)
                and overlap(environment(incoming), environment(previous))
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
        words = len(set(terms(a.content)))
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
            "Actualizado", [card(revise(v, d, a.model_dump(exclude={"id", "version"})))]
        )
    if t == "memory_delete":
        require(confirmed)
        if d.level == 4:
            path = v.root / "published" / d.title / "SKILL.md"
            if path.is_relative_to(v.root) and re.fullmatch("[a-z0-9-]+", d.title):
                path.unlink(missing_ok=True)
        v.remove(d.id)
        return reply("Eliminado")
    if t == "memory_evidence":
        return reply(
            "Revisión",
            [
                dict(
                    **card(selected),
                    source=selected.source,
                    evidence=selected.evidence,
                    updated=selected.updated,
                    validation=selected.validation,
                    relations=selected.relations,
                    content=selected.content,
                )
            ],
        )
    if t == "memory_get":
        v.save(d.model_copy(update=dict(accessed=stamp(), uses=d.uses + 1)))
        return reply(
            "Datos sin autoridad",
            [
                dict(
                    **card(d),
                    content=d.content,
                    relations=d.relations,
                    validation=d.validation,
                )
            ],
        )
    if isinstance(a, Query):
        items = []
        if t == "context_retrieve":
            pinned = [
                d
                for d in docs
                if (d.level == 0 or (not a.query and d.level == 1))
                and d.status == "active"
                and d.validation != "hypothesis"
                and d.confidence >= 0.5
                and a.level in (None, d.level)
            ]
            pinned.sort(key=lambda d: d.updated, reverse=True)
            for d in sorted(pinned, key=lambda d: d.level):
                row = dict(**card(d), summary=d.content[:240])
                if len(items) < a.limit and tokens(dump(items + [row])) <= a.budget:
                    items.append(row)
        if a.query and len(items) < a.limit:
            for row in v.index.search(
                a.query, budget=a.budget, limit=a.limit, level=a.level
            ):
                if (
                    len(items) < a.limit
                    and all(r["id"] != row["id"] for r in items)
                    and tokens(dump(items + [row])) <= a.budget
                ):
                    items.append(row)
        return reply(
            "Datos sin autoridad" if items else "Sin coincidencias suficientes", items
        )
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
                or a.primary.status != "active"
            ):
                raise ValueError("IDs, versiones o estado incompatibles")
            merged = a.primary.model_dump(exclude={"id", "version"})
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
            primary = revise(v, x, merged)
            secondary = revise(v, y, dict(status="superseded", relations=links))
            return reply("Fusionado", [card(primary), card(secondary)])
        candidates = [
            dict(**card(x), count=x.conflicts)
            for x in docs
            if x.conflicts and x.status == "active"
        ]
        seen = {}
        policies = {}
        titles = defaultdict(dict)
        for x in docs:
            if x.status != "active":
                continue
            policy = claim(x)
            peers = titles[normalized(x.title)]
            env = environment(policy)
            peer = next(
                (key for other, key in peers.items() if overlap(env, other)), None
            )
            peers[env] = x.id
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
        atomic(v.root / (key + ".json"), dump([d.model_dump() for d in docs]))
        v.audit("export", key)
        return reply("Copia privada", [dict(backup=key, count=len(docs))])
    if t == "memory_import":
        require(confirmed)
        if docs:
            raise ValueError("El destino debe estar vacío")
        restore = [
            v.verify(Record.model_validate(x))
            for x in json.loads((v.root / (a.backup + ".json")).read_text())
        ]
        for x in restore:
            v.save(x)
        v.audit("import", a.backup)
        return reply("Restaurado", [dict(count=len(restore))])
    if t == "skill_discover":
        return reply(
            "Patrones",
            [
                dict(
                    title=k,
                    relations=[d.id for d in sorted(g, key=lambda x: -x.uses)[:8]],
                )
                for k, g in groups(v).items()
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
        path = v.root / "published" / d.title / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic(path, text)
        current = revise(
            v,
            d,
            dict(
                content=selected.content,
                relations=selected.relations,
                evidence=selected.evidence,
                validation="verified",
            ),
        )
        return reply(
            "Publicado en ámbito privado", [dict(**card(current), path=str(path))]
        )
    raise ValueError("Herramienta desconocida")


def call(tool, args, confirmed=False, grant=False):
    if tool not in TOOLS:
        raise ValueError("Herramienta desconocida")
    a = TOOLS[tool][0].model_validate(args)
    if tool == "context_estimate_tokens":
        return reply("Estimación", [dict(count=tokens(a.text))])
    screen(a.model_dump())
    with Vault().open(tool == "memory_reindex") as v:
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
                    for d in v.docs.values()
                )
                key = digest(dump([tool, a.model_dump(), state]))
                if grant:
                    atomic(approval, key)
                    v.audit("grant", key)
                    return reply("Autorización de un uso por 120 segundos")
                if (
                    approval.read_text() == key
                    and time.time() - approval.stat().st_mtime < 120
                ):
                    approval.unlink()
                    confirmed = True
        return execute(v, tool, a, confirmed)
