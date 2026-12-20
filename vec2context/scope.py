"""Semantic claim scopes for rule exceptions, distinct from Vault isolation.

Security isolation (user/project) lives exclusively in Vault and is never
accepted as a semantic scope key.
"""

from __future__ import annotations

import re

_RESERVED = frozenset({"project", "user", "uid", "owner", "vault", "home"})
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
_VAL_RE = re.compile(r"^[a-z0-9][a-z0-9._:/-]{0,31}$")

_VALUE_ALIASES = {
    "env": {
        "production": "prod",
        "produccion": "prod",
        "development": "dev",
        "desarrollo": "dev",
        "preproduccion": "staging",
        "testing": "test",
        "pruebas": "test",
    },
    "component": {
        "front": "frontend",
        "back": "backend",
        "database": "db",
    },
}


def parse_scope(value: str | None) -> dict[str, str]:
    """Parse canonical or raw semantic scope pairs into a dict."""
    if value is None:
        return {}
    if not isinstance(value, str):
        raise ValueError("El ámbito semántico debe ser texto")
    parts = [part.strip() for part in re.split(r"[,;]", value) if part.strip()]
    if not parts:
        raise ValueError("El ámbito semántico no puede estar vacío")
    if len(parts) > 8:
        raise ValueError("Máximo 8 restricciones de ámbito")
    parsed: dict[str, str] = {}
    for part in parts:
        if "=" not in part:
            raise ValueError("Use el formato clave=valor para scope")
        raw_key, raw_val = part.split("=", 1)
        key = raw_key.strip().casefold()
        val = raw_val.strip().casefold()
        if key in _RESERVED:
            raise ValueError("Las claves de aislamiento no se admiten en scope")
        if not _KEY_RE.fullmatch(key) or not _VAL_RE.fullmatch(val):
            raise ValueError(f"Restricción de ámbito inválida: {part}")
        if key in parsed:
            raise ValueError(f"Clave de ámbito duplicada: {key}")
        val = _VALUE_ALIASES.get(key, {}).get(val, val)
        parsed[key] = val
    return parsed


def normalize_scope(value: str | None) -> str | None:
    """Return canonical comma-separated sorted scope string, or None."""
    if value is None:
        return None
    parsed = parse_scope(value)
    return ",".join(f"{k}={parsed[k]}" for k in sorted(parsed))


def specificity(value: str | None) -> int:
    return len(parse_scope(value))


def scopes_overlap(left: str | None, right: str | None) -> bool:
    """True if no shared key has conflicting values (general overlaps specific)."""
    a = parse_scope(left)
    b = parse_scope(right)
    return all(a[k] == b[k] for k in a.keys() & b.keys())


def scopes_conflict(left: str | None, right: str | None) -> bool:
    """Two claims can only contradict each other when their scopes match exactly."""
    return parse_scope(left) == parse_scope(right)


def is_exception(general: str | None, specific: str | None) -> bool:
    """True when `general` is a strict subset of `specific`."""
    a = parse_scope(general)
    b = parse_scope(specific)
    return len(a) < len(b) and all(b.get(k) == v for k, v in a.items())


def effective_scope_str(note_scope: str | None, env: str = "") -> str:
    """Combine explicit Draft.scope with an inferred environment when absent."""
    parsed = parse_scope(note_scope)
    if env and "env" not in parsed:
        parsed["env"] = _VALUE_ALIASES["env"].get(env.casefold(), env.casefold())
    if not parsed:
        return ""
    return ",".join(f"{k}={parsed[k]}" for k in sorted(parsed))
