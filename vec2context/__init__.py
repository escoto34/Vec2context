import argparse
import json
import sys
from .api import TOOLS, call, Result, reply
from pydantic import ValidationError

__all__ = ["call", "main"]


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

    server = Server("vec2context")

    @server.list_tools()
    async def tools():
        return [
            Tool(
                name=name,
                description=desc,
                inputSchema=schema.model_json_schema(),
                outputSchema=Result.model_json_schema(),
            )
            for name, (schema, desc) in TOOLS.items()
        ]

    @server.call_tool(validate_input=False)
    async def handle(name, arguments):
        return await anyio.to_thread.run_sync(safe, name, arguments)

    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tool", choices=["serve", *TOOLS])
    parser.add_argument(
        "json", nargs="?", default="{}", help="JSON object or - for stdin"
    )
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument(
        "--grant",
        action="store_true",
        help="Authorize one matching MCP call for 120 seconds",
    )
    a = parser.parse_args()
    if a.tool == "serve":
        import asyncio

        asyncio.run(serve())
        return
    try:
        args = json.loads(sys.stdin.read() if a.json == "-" else a.json)
    except ValueError:
        parser.error("Invalid JSON")
    result = safe(a.tool, args, a.confirm, a.grant)
    print(json.dumps(result, ensure_ascii=False))
    if not result["ok"]:
        sys.exit(1)
