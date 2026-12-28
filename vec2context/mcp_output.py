"""Validated MCP responses for one server and its fixed tool catalog."""

import json

import jsonschema
from mcp.types import CallToolResult, TextContent
from pydantic_core import to_json

from . import settings


class OutputEncoder:
    def __init__(self, surface):
        self._schemas = {
            spec["name"]: spec["outputSchema"] for spec in surface.catalog()
        }
        self._validators = {}
        self._compact = settings.get("VEC_MCP_TEXT") == "compact"

    def __call__(self, name, result):
        # Returning CallToolResult bypasses SDK normalization and validation.
        # Only advertised tools may create entries. Validate every response.
        if name not in self._schemas:
            return self.error("Unknown tool")
        if name not in self._validators:
            schema = self._schemas[name]
            cls = jsonschema.validators.validator_for(schema)
            cls.check_schema(schema)
            self._validators[name] = cls(schema)
        try:
            self._validators[name].validate(result)
        except jsonschema.ValidationError:
            return self.error("Invalid tool result")
        text = (
            to_json(result).decode("utf-8")
            if self._compact
            else json.dumps(result, indent=2)
        )
        return CallToolResult(
            content=[TextContent(type="text", text=text)], structuredContent=result
        )

    @staticmethod
    def error(message):
        return CallToolResult(
            isError=True, content=[TextContent(type="text", text=message)]
        )
