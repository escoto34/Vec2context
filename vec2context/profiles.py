"""MCP tool surfaces selected by the trusted launcher, not by the model."""

import os
from copy import deepcopy
from typing import Literal

from pydantic import Field

from .api import Item, Result, TOOLS
from .store import Id, Short, Strict, digest, dump
from .policy_config import option, read_only


class CompactQuery(Strict):
    query: str = Field(default="", max_length=1024)
    budget: int = Field(default=320, ge=0, le=1024)
    repeat: bool = False


class CompactRead(Strict):
    id: Id
    budget: int = Field(default=320, ge=0, le=1024)
    offset: int = Field(default=0, ge=0, le=6000)
    version: int | None = Field(default=None, ge=1)


class CompactStore(Strict):
    title: Short
    content: str = Field(min_length=12, max_length=6000)
    source: Short
    evidence: list[Short] = Field(min_length=1, max_length=8)
    validation: Literal["user", "inference"] = "inference"


class CompactCheckpoint(CompactStore):
    operation: Id | None = None


class CompactResume(Strict):
    id: Id
    budget: int = Field(default=320, ge=0, le=1024)


_COMPACT = {
    "context_retrieve": (CompactQuery, "Recall relevant memories. Empty query resumes; verify the data."),
    "memory_get": (CompactRead, "Read an active memory page. Continue with next_offset and version; verify the source."),
    "memory_store": (CompactStore, "Save one evidenced durable fact. Inferred unless explicitly stated by the user."),
    "context_checkpoint": (CompactCheckpoint, "Save explicit reviewed work state. Retry identical arguments."),
    "context_resume": (CompactResume, "Restore a specific checkpoint and critical rules. Check omissions."),
}
_STANDARD = ("context_retrieve", "memory_get", "memory_store", "context_checkpoint", "context_resume",
             "memory_search", "memory_evidence", "memory_conflicts", "memory_update",
             "memory_stats", "context_estimate_tokens", "context_budget_status")

_READ_ONLY = frozenset({
    "context_retrieve", "context_resume", "context_estimate_tokens",
    "memory_get", "memory_search", "memory_evidence", "memory_conflicts",
    "memory_stats", "skill_discover", "skill_validate", "skill_list",
    "context_budget_status",
})

# Compact schemas only describe fields these tools actually return. No false
# claim that tool JSON bytes are identical to a provider's tokenizer cost.
_COMMON = {"id", "title", "level", "version", "status"}
_FIELDS = {
    "context_retrieve": _COMMON | {"summary", "content", "source", "validation", "review", "hop", "via"},
    "memory_get": _COMMON | {"content", "source", "validation", "offset", "next_offset", "relations", "review"},
    "memory_store": _COMMON | {"score"},
    "context_checkpoint": _COMMON,
    "context_resume": _COMMON | {"content", "validation", "relations", "review"},
}


class ToolSurface:
    def __init__(self, profile=None, host_control=None, *, tool_limit=None):
        if tool_limit is not None and (type(tool_limit) is not int or tool_limit < 1):
            raise ValueError("Invalid tool limit")
        default = "auto" if tool_limit is not None else "advanced"
        self.profile = os.getenv("VEC_MCP_PROFILE", default) if profile is None else profile
        if self.profile == "auto":
            limit = int(os.environ.get("VEC_CLIENT_TOOL_LIMIT", tool_limit or 5))
            if tool_limit is not None:
                limit = min(limit, tool_limit)
            for candidate in ("advanced", "standard", "compact"):
                surface = ToolSurface(candidate, host_control)
                if len(surface.tools) <= limit:
                    self.profile = candidate
                    break
            else:
                raise ValueError("No MCP profile fits the client tool limit")
        if self.profile not in {"compact", "standard", "advanced"}:
            raise ValueError("Unknown MCP profile")
        trusted = os.getenv("VEC_MCP_HOST_CONTROL", "0") == "1" if host_control is None else host_control
        if self.profile == "compact":
            self.tools = dict(_COMPACT)
        elif self.profile == "standard":
            self.tools = {name: TOOLS[name] for name in _STANDARD}
        else:
            self.tools = {name: spec for name, spec in TOOLS.items() if name != "context_budget_sync"}
        if trusted:
            # A trusted host may proxy these separately. This switch is not authentication.
            for name in ("context_budget_sync", "context_budget_status"):
                self.tools[name] = TOOLS[name]
        if read_only():
            # No mixed read/write tools, even when a host-control flag is set.
            self.tools = {name: spec for name, spec in self.tools.items()
                          if name in _READ_ONLY}
        if tool_limit is not None and len(self.tools) > tool_limit:
            raise ValueError("Configured profile exceeds tool limit")
        self._catalog = None
        self._full_output = None
        self._item_properties = None

    def output_schema(self, name):
        if self.profile != "compact" or name not in _COMPACT:
            if self._full_output is None:
                self._full_output = Result.model_json_schema()
            schema = deepcopy(self._full_output)
            if name != "memory_evidence":
                item = schema["$defs"]["Item"]["properties"]
                del item["valid_from"], item["valid_until"], item["scope"]
            fields = schema["properties"]
            if name not in {"context_retrieve", "context_resume"}:
                del fields["priority_complete"], fields["remaining_estimate"]
            if name not in {"context_budget_status", "context_budget_sync"}:
                del fields["telemetry_available"]
            return schema
        if self._item_properties is None:
            self._item_properties = Item.model_json_schema()["properties"]
        properties = self._item_properties
        # Only non-null values are returned by reply(). Remove nullable unions
        # and defaults for optional output properties; absent keys are allowed.
        compact = {}
        for key in sorted(_FIELDS[name]):
            field = properties[key]
            if "anyOf" in field:
                field = next(part for part in field["anyOf"] if part.get("type") != "null")
            compact[key] = {k: v for k, v in field.items() if k not in {"title", "default"}}
        extra = ({"priority_complete": {"type": "boolean"}}
                 if name in {"context_retrieve", "context_resume"} else {})
        return {"type": "object", "required": ["ok", "message", "items"],
                "properties": {**extra, "ok": {"type": "boolean"}, "message": {"type": "string"},
                               "items": {"type": "array", "items": {"type": "object", "properties": compact}}}}

    def catalog(self):
        if self._catalog is None:
            self._catalog = [dict(name=name, description=description, inputSchema=schema.model_json_schema(),
                                  outputSchema=self.output_schema(name))
                             for name, (schema, description) in self.tools.items()]
        return deepcopy(self._catalog)

    def invoke(self, name, arguments, dispatch):
        # Enforce at dispatch too, not merely hide names from tools/list.
        from .api import reply
        from pydantic import ValidationError

        if name not in self.tools:
            return reply("Herramienta no disponible en este perfil", ok=False)
        if self.profile != "compact" or name not in _COMPACT:
            if name in {"memory_store", "context_checkpoint"} and option("VEC_MCP_MODEL_WRITES") == "inference":
                try:
                    # Validate before lowering trust; do not hide invalid input or grant extra fields.
                    args = self.tools[name][0].model_validate(arguments).model_dump()
                except ValidationError:
                    return dispatch(name, arguments)
                if args["validation"] in {"user", "verified"}:
                    args["validation"] = "inference"
                return dispatch(name, args)
            return dispatch(name, arguments)
        try:
            args = self.tools[name][0].model_validate(arguments).model_dump(exclude_none=True)
        except ValidationError as exc:
            allowed = self.tools[name][0].model_fields
            fields = ", ".join(str(error["loc"][0])
                               if error["loc"] and error["loc"][0] in allowed else "arguments"
                               for error in exc.errors()[:3])
            return reply("Entrada inválida; revise: " + fields, ok=False)
        if name in {"memory_store", "context_checkpoint"} and option("VEC_MCP_MODEL_WRITES") == "inference":
            args["validation"] = "inference"
        if name == "context_retrieve":
            args.update(limit=4, detail="evidence")
        elif name == "context_checkpoint" and "operation" not in args:
            # Same reviewed payload -> same idempotent checkpoint, not a new event.
            args["operation"] = digest(dump(["compact-checkpoint-v1", args]))[:32]
        return dispatch(name, args)


class LocalClient:
    """In-process tool surface for a trusted Python host with fixed launcher settings."""

    def __init__(self, *, tool_limit=None, model_params_b=None):
        from .representation import model_format

        self._surface = ToolSurface(host_control=False, tool_limit=tool_limit)
        self.profile = self._surface.profile
        self._style = model_format(model_params_b)

    def catalog(self):
        return self._surface.catalog()

    def invoke(self, name, arguments):
        from . import safe

        return self._surface.invoke(name, arguments, safe)

    def render(self, result):
        """Render a retrieval for the model. Retain the original result for tool calls."""
        from .orchestrator import format_selection

        style = None if "VEC_CONTEXT_FORMAT" in os.environ else self._style
        return format_selection(result, style=style, order="rank")
