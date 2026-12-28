import argparse
import json
import sys
from .api import TOOLS, call, reply
from .store import unique_object
from .profiles import LocalClient
from pydantic import ValidationError

__all__ = ["call", "main", "LocalClient"]


def safe(tool, args, confirmed=False, grant=False):
    try:
        return call(tool, args, confirmed, grant)
    except ValidationError as exc:
        return reply(
            "Entrada inválida: "
            + ", ".join(
                (
                    "campo desconocido"
                    if e["type"] == "extra_forbidden"
                    else str(e["loc"])
                )
                + " "
                + e["type"]
                for e in exc.errors()[:4]
            ),
            ok=False,
        )
    except (ValueError, PermissionError, TimeoutError) as exc:
        return reply(str(exc)[:200], ok=False)
    except FileNotFoundError:
        return reply("Falta copia o modelo configurado", ok=False)
    except Exception:
        return reply(
            "Error de almacenamiento. Revise permisos, modelo e índice.", ok=False
        )


async def serve():
    import anyio
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool

    from .mcp_output import OutputEncoder
    from .profiles import ToolSurface

    surface = ToolSurface()
    encode = OutputEncoder(surface)
    server = Server("vec2context")

    @server.list_tools()
    async def tools():
        return [Tool(**spec) for spec in surface.catalog()]

    @server.call_tool(validate_input=False)
    async def handle(name, arguments):
        result = await anyio.to_thread.run_sync(surface.invoke, name, arguments, safe)
        return encode(name, result)

    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tool", choices=["serve", "doctor", "review-queue", *TOOLS])
    parser.add_argument(
        "json", nargs="?", default="{}", help="JSON object or - for stdin"
    )
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument(
        "--grant",
        action="store_true",
        help="Authorize one matching MCP call for 120 seconds",
    )
    if sys.argv[1:2] == ["doctor"] and sys.argv[2:] not in ([], ["-"], ["-h"], ["--help"]):
        parser.error("doctor accepts only optional - for a prompt on stdin")
    a = parser.parse_args()
    if a.tool == "doctor":
        from .doctor import diagnose

        if a.confirm or a.grant or a.json not in ("{}", "-"):
            parser.error("doctor accepts only optional - for a prompt on stdin")
        prompt = None
        if a.json == "-":
            try:
                prompt = sys.stdin.buffer.read(16385).decode("utf8")
            except UnicodeDecodeError:
                parser.error("Expected UTF-8")
            if len(prompt) > 4096:
                parser.error("Prompt exceeds 4096 characters")
        report = diagnose(prompt)
        print(json.dumps(report))
        if not report["ok"]:
            sys.exit(1)
        return
    if a.tool == "review-queue":
        from .consolidation import build_review_queue
        from .store import Vault

        if a.confirm or a.grant or a.json != "{}":
            parser.error("review-queue does not accept arguments")
        with Vault().open(index=False) as v:
            queue = build_review_queue(v._records())
        print(json.dumps({"ok": True, "count": len(queue), "items": [p.to_dict() for p in queue]}, ensure_ascii=False))
        return
    if a.tool == "serve":
        import asyncio

        asyncio.run(serve())
        return
    try:
        raw = sys.stdin.buffer.read(2_097_153) if a.json == "-" else a.json.encode()
        if len(raw) > 2_097_152:
            parser.error("JSON exceeds 2 MiB")
        args = json.loads(raw.decode("utf8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        parser.error("Invalid JSON")
    result = safe(a.tool, args, a.confirm, a.grant)
    print(json.dumps(result, ensure_ascii=False))
    if not result["ok"]:
        sys.exit(1)
