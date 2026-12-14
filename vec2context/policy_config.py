"""Trusted-launcher feature switches for controlled rollout and ablation."""

import os

_DEFAULTS = {
    "off": ("off", "off", "declared"),
    "core": ("conservative", "warn", "inference"),
    "adaptive": ("conservative", "warn", "inference"),
    "strict": ("conservative", "strict", "inference"),
    "lab": ("conservative", "warn", "inference"),
}
_OPTIONS = {
    "VEC_PREVENTIVE_RECALL": (0, {"off", "conservative", "all"}),
    "VEC_EVIDENCE_POLICY": (1, {"off", "warn", "strict"}),
    "VEC_MCP_MODEL_WRITES": (2, {"declared", "inference"}),
}


def option(name):
    preset = os.getenv("VEC_CONTEXT_POLICY", "off")
    if preset not in _DEFAULTS:
        raise ValueError("Unknown context policy preset")
    i, allowed = _OPTIONS[name]
    value = os.getenv(name, _DEFAULTS[preset][i])
    if value not in allowed:
        raise ValueError("Unknown policy option: " + name)
    return value


def relation_depth():
    preset = os.getenv("VEC_CONTEXT_POLICY", "off")
    if preset not in _DEFAULTS:
        raise ValueError("Unknown context policy preset")
    value = os.getenv("VEC_RELATION_DEPTH", "2" if preset == "lab" else "0")
    if value not in {"0", "1", "2", "3"}:
        raise ValueError("VEC_RELATION_DEPTH must be 0–3")
    return int(value)

def read_only():
    """Launcher-owned policy, never a model tool argument."""
    value = os.getenv("VEC_MCP_READ_ONLY", "0")
    if value not in {"0", "1"}:
        raise ValueError("VEC_MCP_READ_ONLY must be 0 or 1")
    return value == "1"
