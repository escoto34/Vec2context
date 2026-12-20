"""Local preflight. Never open a vault, execute retrieval or return free text."""
import os
from importlib.util import find_spec
from pathlib import Path

from . import orchestrator, policy_config, settings as env_settings, telemetry
from .budget import BudgetManager, encoded
from .preventive import plan_recall
from .profiles import ToolSurface


def diagnose(prompt=None):
    errors = []
    config = {}

    def check(name, read):
        try:
            config[name] = read()
        except (ValueError, OSError, OverflowError):
            errors.append(name)

    for name in policy_config._OPTIONS:
        check(name, lambda: policy_config.option(name))
    check("VEC_RELATION_DEPTH", policy_config.relation_depth)
    check("VEC_MCP_READ_ONLY", policy_config.read_only)
    check("VEC_ADAPTIVE_CONTEXT", orchestrator.mode)
    check("VEC_CONTEXT_CEILING", telemetry.capacity_ceiling)
    snap = env_settings.snapshot(redact_paths=True)
    for name, entry in snap.items():
        if not entry["valid"] and name not in errors:
            errors.append(name)

    if "VEC_MCP_READ_ONLY" in config:
        try:
            surface = ToolSurface()
            config.update(profile=surface.profile, tools=len(surface.tools),
                          catalog_bytes=len(encoded(surface.catalog())))
        except (ValueError, OverflowError):
            errors.append("VEC_MCP_PROFILE_OR_TOOL_LIMIT")

    config["backend"] = "hash"
    if directory := os.getenv("VEC_E5_DIR"):
        config["backend"] = "e5_requested"
        if any(find_spec(module) is None for module in ("onnxruntime", "tokenizers", "numpy")):
            errors.append("dense_dependencies")
        for name in ("model.onnx", "tokenizer.json"):
            try:
                path = Path(directory) / name
                if path.is_file() and path.stat().st_size and os.access(path, os.R_OK):
                    continue
            except OSError:
                pass
            errors.append(name)

    action = "unknown"
    status = "disabled"
    try:
        settings = telemetry.settings()
        if settings:
            sample = telemetry.read(*settings)
            manager = BudgetManager()
            if sample and manager.observe(*sample):
                status = "fresh"
                action = manager.action
            else:
                status = "unavailable"
                errors.append("telemetry_unavailable")
    except (ValueError, OSError, RecursionError):
        status = "invalid"
        errors.append("telemetry_settings")

    mode = config.get("VEC_PREVENTIVE_RECALL")
    if errors:
        reason = "preflight_failed"
    elif mode == "off":
        reason = "disabled"
    elif prompt is None:
        reason = "not_requested"
    elif not (plan := plan_recall(prompt, mode=mode, profile=config["profile"])):
        reason = "no_plan"
    elif action == "stop_retrieval":
        reason = "budget_blocked"
    else:
        reason = plan.reason
    return dict(ok=not errors, errors=errors, config=config, telemetry=status,
                sample_action=action, preventive=reason)
