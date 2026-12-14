"""Opt-in, bounded intent routing. No transcript reading, persistence or LLM calls."""

from dataclasses import dataclass
import os
import re
import unicodedata

from .store import screen
from .policy_config import option

# These are broad dependencies rather than answers or hard-coded project facts.
_DOMAINS = (
    ("auth authentication authorization autenticacion autorizacion login signin oauth jwt session sessions sesion sesiones passwords permisos access", "authentication autenticacion authorization permisos session oauth jwt"),
    ("database databases db sql sqlite postgres postgresql mysql mariadb migration migrations migracion migraciones schema esquema persistencia storage", "database base datos migration migracion schema persistencia"),
    ("frontend ui ux css html react vue angular svelte design diseno layout interfaz responsive componentes components", "frontend interfaz design diseno componentes css"),
    ("api backend endpoint endpoints http rest graphql router routes rutas servidor server", "backend api endpoint rutas contrato server"),
    ("deploy deployment release ci cd pipeline docker kubernetes hosting production produccion staging despliegue publicar", "deployment despliegue ci produccion staging release"),
    ("security seguridad secrets encryption cifrado tls ssl vulnerability vulnerabilidad permisos", "security seguridad permisos tls cifrado"),
    ("test tests testing pytest unit integration pruebas prueba regression regresion", "tests pruebas integration regresion fixtures"),
    ("performance rendimiento optimize optimizar optimiza latency latencia cache memory memoria benchmark benchmarks", "performance rendimiento latency latencia cache benchmark"),
    ("backup backups respaldo respaldos retention retencion restore restaurar recovery recuperacion", "backup respaldo retention retencion restore"),
    ("dependency dependencies dependencias version versions upgrade actualizar update library libreria package paquete", "dependency dependencias version compatibilidad upgrade"),
)
_DOMAINS = tuple((frozenset(a.split()), b.split()) for a, b in _DOMAINS)
_ACTIONS = frozenset("add implement build create change modify fix debug refactor migrate deploy continue resume remember update remove replace optimize review test anade agrega implementa crea cambia modifica corrige arregla depura refactoriza migra despliega continua retoma recuerda actualiza elimina reemplaza optimiza revisa prueba hazlo".split())
_STOP = frozenset("a al and are as at be by can como con cual de del do does el en es esta for from how i in is it la las los me mi my of on or para por que se the to un una we what when where which why with y you please favor haz quiero necesito puedes esto este eso".split())
_CONTINUE = frozenset("continue resume continua retoma continuar hazlo prosigue".split())
_GREETING = frozenset("hi hello hola gracias thanks buenos buenas dias noches tardes adios bye ok vale si no".split())


@dataclass(frozen=True)
class RecallPlan:
    query: str
    budget: int
    limit: int
    reason: str


def plan_recall(prompt, *, mode="conservative", profile="advanced"):
    """Return a small search plan, or None for unrelated/unsafe input.

    Unknown prompts are not automatically memories. A continuation without
    useful terms uses a targeted L0/L1 resume. Never return raw user text.
    """
    if mode == "off" or not isinstance(prompt, str) or not 0 < len(prompt) <= 4096:
        return None
    if mode not in {"conservative", "all"}:
        raise ValueError("Unknown preventive recall mode")
    if prompt.lstrip().startswith("["):
        return None  # explicit hook commands keep precedence
    try:
        screen(prompt)
    except ValueError:
        return None
    clean = unicodedata.normalize("NFKD", prompt.casefold())
    clean = "".join(c for c in clean if not unicodedata.combining(c))
    words = re.findall(r"[^\W_]+", clean)
    vocab = set(words)
    if not vocab or vocab <= _GREETING:
        return None
    domain_words = []
    for signals, aliases in _DOMAINS:
        if vocab & signals:
            domain_words.extend(aliases)
    if os.getenv("VEC_INTENT_FOCUS") == "1":
        # Qualify ambiguous verbs such as publish or prune with their objects.
        topics = []
        if (vocab & {"snapshot", "snapshots", "backup", "backups", "respaldo", "respaldos",
                     "copias", "retention", "retencion"}):
            topics.extend("backup retention snapshots respaldo retencion".split())
        if (vocab & {"release", "releases", "deployment", "despliegue"} or
                (vocab & {"publicar", "publicacion", "publication", "publish", "ship"} and
                 vocab & {"build", "version", "versions", "artifact", "package", "paquete"})):
            topics.extend("release deployment checks despliegue".split())
        if (vocab & {"login", "signin", "session", "sessions", "sesion", "sesiones",
                     "authentication", "autenticacion"} or {"sign", "in"} <= vocab):
            topics.extend("session authentication login sesion autenticacion".split())
        if topics:
            domain_words = topics
    continuation = bool(vocab & _CONTINUE)
    useful = [w for w in words if w not in _STOP | _ACTIONS | _CONTINUE | _GREETING and len(w) <= 64]
    if not useful and not continuation:
        return None
    if mode == "conservative" and not (domain_words or continuation or vocab & _ACTIONS):
        return None
    # Keep original identifiers ahead of aliases. Limit total terms to FTS cap.
    query = " ".join(list(dict.fromkeys(useful[:16] + domain_words))[:24])[:400]
    budget, limit = (200, 2) if profile == "compact" else (320, 3)
    return RecallPlan(query, budget, limit, "resume" if not query else "task")


def configured_plan(prompt, profile):
    return plan_recall(prompt, mode=option("VEC_PREVENTIVE_RECALL"), profile=profile)


def retrieve(plan, invoke):
    """Host-side entry point; send through the SAME budget-managed MCP process.

    Returns ordinary untrusted tool data. The caller decides whether to show
    safe handles or place this response in a tool-data channel, never system text.
    """
    if plan is None:
        return None
    return invoke("context_retrieve", {"query": plan.query, "budget": plan.budget,
                                       "limit": plan.limit, "detail": "evidence"})
