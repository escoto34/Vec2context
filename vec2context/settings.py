"""Typed, dynamic registry of VEC_* environment configuration.

Values are read on demand from os.environ so existing tests using
monkeypatch.setenv keep working without module reloads.
"""

from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class SettingSpec:
    name: str
    default: str
    group: str
    allowed: tuple[str, ...] | None = None
    description: str = ""


REGISTRY: tuple[SettingSpec, ...] = (
    SettingSpec("VEC_HOME", "~/.local/share/vec2context", "storage", description="Base directory for private vaults"),
    SettingSpec("VEC_PROJECT", "", "storage", description="Explicit project scope override"),
    SettingSpec("VEC_TRACK_USAGE", "1", "storage", ("0", "1", "sidecar"), "Usage counter persistence mode"),
    SettingSpec("VEC_RECORD_CACHE", "1", "storage", ("0", "1"), "Bounded process-local validated note cache"),
    SettingSpec("VEC_FS_EVENTS", "0", "storage", ("0", "1"), "Linux inotify watcher for warm cache"),
    SettingSpec("VEC_LARGE_CACHE", "0", "storage", ("0", "1"), "Raise record cache ceiling with or without FS events"),
    SettingSpec("VEC_INDEX_MANIFEST", "0", "storage", ("0", "1"), "Persistent Markdown digest hints in SQLite manifest"),
    SettingSpec("VEC_DUPLICATE_INDEX", "1", "storage", ("0", "1"), "Exact candidate pruning index for duplicate checks"),
    SettingSpec("VEC_VECTOR_BACKEND", "exact", "retrieval", ("exact", "hnsw", "hnsw-int8"), "Vector similarity backend"),
    SettingSpec("VEC_E5_DIR", "", "retrieval", description="Local E5 ONNX model directory"),
    SettingSpec("VEC_CODE_TERMS", "0", "retrieval", ("0", "1"), "Expand camelCase identifiers in search"),
    SettingSpec("VEC_WINDOW_POLICY", "fixed", "retrieval", ("fixed", "markdown", "code"), "Chunking policy for dense indexing"),
    SettingSpec("VEC_TOPIC_ROUTING", "off", "retrieval", ("off", "auto", "topic"), "Optional topic-routed retrieval"),
    SettingSpec("VEC_RELATION_DEPTH", "0", "retrieval", ("0", "1", "2", "3"), "Explicit graph expansion depth"),
    SettingSpec("VEC_CONTEXT_POLICY", "off", "policy", ("off", "core", "adaptive", "strict", "lab"), "Trusted-launcher policy preset"),
    SettingSpec("VEC_PREVENTIVE_RECALL", "off", "policy", ("off", "conservative", "all"), "Preventive recall trigger mode"),
    SettingSpec("VEC_EVIDENCE_POLICY", "off", "policy", ("off", "warn", "strict"), "Evidence anchor verification mode"),
    SettingSpec("VEC_EVIDENCE_ROOT", "", "policy", description="Canonical directory for local evidence anchors"),
    SettingSpec("VEC_MCP_PROFILE", "advanced", "mcp", ("compact", "standard", "advanced", "auto"), "MCP tool surface profile"),
    SettingSpec("VEC_MCP_TEXT", "pretty", "mcp", ("pretty", "compact"), "JSON text accompanying structured tool results"),
    SettingSpec("VEC_CLIENT_TOOL_LIMIT", "5", "mcp", description="Maximum tool count when VEC_MCP_PROFILE=auto"),
    SettingSpec("VEC_MCP_HOST_CONTROL", "0", "mcp", ("0", "1"), "Expose budget sync/status tools to trusted host"),
    SettingSpec("VEC_MCP_READ_ONLY", "0", "mcp", ("0", "1"), "Disable all write/mutating MCP tools"),
    SettingSpec("VEC_MCP_MODEL_WRITES", "declared", "mcp", ("declared", "inference"), "Trust downgrade for model writes"),
    SettingSpec("VEC_ADAPTIVE_CONTEXT", "off", "adaptive", ("off", "selective", "auto"), "Adaptive context orchestrator mode"),
    SettingSpec("VEC_CONTEXT_FORMAT", "json", "adaptive", description="Context presentation format override"),
    SettingSpec("VEC_CONTEXT_CEILING", "", "telemetry", description="Hard context token ceiling"),
    SettingSpec("VEC_TELEMETRY_FILE", "", "telemetry", description="Path to trusted host telemetry sample"),
    SettingSpec("VEC_TELEMETRY_SESSION", "", "telemetry", description="Session identifier for telemetry matching"),
)

_BY_NAME = {spec.name: spec for spec in REGISTRY}


def get(name: str) -> str:
    spec = _BY_NAME[name]
    value = os.getenv(name, spec.default)
    if spec.allowed is not None and value not in spec.allowed:
        raise ValueError(f"Valor inválido para {name}: {value!r}")
    return value


def snapshot(*, redact_paths: bool = True) -> dict[str, dict]:
    """Return validated settings grouped by name without leaking private paths."""
    out: dict[str, dict] = {}
    for spec in REGISTRY:
        raw = os.environ.get(spec.name)
        is_set = raw is not None
        value = raw if is_set else spec.default
        valid = spec.allowed is None or value in spec.allowed
        display = "<configured>" if (redact_paths and is_set and spec.name in {
            "VEC_HOME", "VEC_PROJECT", "VEC_E5_DIR", "VEC_EVIDENCE_ROOT",
            "VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION",
        }) else value
        out[spec.name] = {
            "group": spec.group,
            "is_set": is_set,
            "valid": valid,
            "value": display,
        }
    return out
