"""Conservative bilingual policy comparisons. Never infer a value from similarity."""

import re
import unicodedata
from .scope import effective_scope_str, parse_scope
from .store import Draft

Scope = tuple[str, tuple[str, ...], str]
Claim = tuple[Scope, int | str]

_ALIASES = {
    "port": "port puerto",
    "retention": "retention retencion conservar conservarse conservacion",
    "timeout": "timeout espera",
    "dev": "dev development desarrollo",
    "prod": "prod production produccion",
    "staging": "staging preproduccion",
    "test": "test testing pruebas",
    "file": "file files archivo archivos archive archives",
    "backup": "backup backups respaldo respaldos",
    "log": "log logs registro registros",
    "server": "server servidor",
    "cache": "cache caching",
    "tls": "tls",
    "compression": "compression compresion",
    "enabled": "enabled enable activo activado habilitado habilitada activada",
    "disabled": "disabled disable inactivo desactivado deshabilitado deshabilitada desactivada",
}
_CANON = {word: key for key, names in _ALIASES.items() for word in names.split()}
_ENV = {"prod", "dev", "test", "staging"}
_UNITS = {
    word: factor
    for factor, words in [
        (1, "ms millisecond milliseconds milisegundos"),
        (1000, "s sec second seconds segundo segundos"),
        (60000, "min minute minutes minuto minutos"),
        (3600000, "h hour hours hora horas"),
        (86400000, "d day days dia dias"),
        (604800000, "week weeks semana semanas"),
    ]
    for word in words.split()
}
_NUMBERS = {
    word: i
    for names in (
        "zero one two three four five six seven eight nine ten",
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez",
    )
    for i, word in enumerate(names.split())
}
_FILLER = set(
    "el la los las del de en para del the of for on a an is es data datos duration duracion tiempo periodo period policy politica config configuration configuracion setting settings value valor limite limit".split()
)


def _words(text):
    clean = unicodedata.normalize("NFKD", text.casefold())
    clean = "".join(c for c in clean if not unicodedata.combining(c))
    return [_CANON.get(w, w) for w in re.findall(r"[a-z]+|[0-9]+", clean)]


def claim(d: Draft) -> Claim | None:
    """Return (property, subject, environment), value for an unambiguous policy."""
    if d.level not in (0, 2) or d.status != "active" or d.validation == "hypothesis":
        return None
    if re.search(r"\d[.,]\d|\d\s*[-–]\s*\d", d.content):
        return None
    title = _words(d.title)
    words = title + _words(d.content)
    attrs = set(title) & {"port", "timeout", "retention", "cache", "tls", "compression"}
    if len(attrs) != 1 or set(words) & {
        "not",
        "no",
        "nunca",
        "never",
        "except",
        "unless",
        "excepto",
    }:
        return None
    attr = attrs.pop()
    # A later sentence can describe a secondary use of the same value.
    context = title + _words(re.split(r"[.!?]", d.content, maxsplit=1)[0])
    environments = set(context) & _ENV
    if len(environments) > 1:
        return None
    env = next(iter(environments), "")
    parsed_scope = parse_scope(d.scope)
    if "env" in parsed_scope and env and parsed_scope["env"] != env:
        return None
    scope_key = effective_scope_str(d.scope, env)
    ignore = _FILLER | _ENV | {attr, "enabled", "disabled"}
    if attr == "port":
        ignore.add("tcp")
        values = {
            int(w)
            for w in words
            if w.isdigit() and 1 <= len(w) <= 5 and 0 < int(w) <= 65535
        }
    elif attr in {"timeout", "retention"}:
        ignore.update(_UNITS)
        values = set()
        for number, unit in zip(words, words[1:]):
            if unit in _UNITS and (
                number in _NUMBERS or number.isdigit() and len(number) < 10
            ):
                value = _NUMBERS[number] if number in _NUMBERS else int(number)
                values.add(value * _UNITS[unit])
        if attr == "retention":
            resources = set(words) & {"file", "backup", "log"}
            if len(resources) > 1:
                return None
            ignore.update(resources)
    else:
        values = set(words) & {"enabled", "disabled"}
    if len(values) != 1:
        return None
    subject = set(title) - ignore
    subject = {w for w in subject if not w.isdigit() and w not in _NUMBERS}
    if d.entities:
        subject = {e.casefold() for e in d.entities}
    if attr == "retention":
        subject.update(resources)
    if not subject and attr in {"port", "timeout"}:
        return None
    return (attr, tuple(sorted(subject)), scope_key), values.pop()
