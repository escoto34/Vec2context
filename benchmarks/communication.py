"""Isolated MCP and codec probes. Run from the repository root with python -m benchmarks.communication."""

import asyncio
from contextlib import AsyncExitStack
from importlib.metadata import version
import json
import os
from pathlib import Path
import random
from statistics import median, mean
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import jsonschema
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from vec2context import LocalClient, safe, serve
from vec2context.profiles import ToolSurface

ROUNDS = 7
TOOL = "context_retrieve"


def cached_validation(rust=False):
    # Only for the fixed, trusted schemas of these disposable sessions.
    cache = {}

    def validate(instance, schema):
        if id(schema) not in cache:
            cls = jsonschema.validators.validator_for(schema)
            cls.check_schema(schema)
            if rust:
                import jsonschema_rs

                validator = jsonschema_rs.validator_for(schema, offline=True)
            else:
                validator = cls(schema)
            cache[id(schema)] = (schema, validator)
        validator = cache[id(schema)][1]
        if rust:
            import jsonschema_rs

            try:
                validator.validate(instance)
            except jsonschema_rs.ValidationError as exc:
                raise jsonschema.ValidationError("Invalid synthetic result") from exc
        else:
            validator.validate(instance)

    return validate


def server(mode):
    # The SDK control receives a plain dict, so the SDK validates and
    # normalizes it. The cache arms exercise the shipping encoder unchanged.
    def sdk_encoder(surface):
        def encode(name, result):
            if mode == "dense":
                text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
                return [TextContent(type="text", text=text)], result
            return result

        return encode

    if mode == "cache_dense":
        os.environ["VEC_MCP_TEXT"] = "compact"
    if mode in ("default", "dense", "compact", "cache_rust"):
        if mode == "cache_rust":
            jsonschema.validate = cached_validation(True)
        with patch("vec2context.mcp_output.OutputEncoder", sdk_encoder):
            asyncio.run(serve())
    else:
        asyncio.run(serve())


def fixture():
    queries = []
    for line in Path(__file__).with_name("programming.tsv").read_text().splitlines():
        title, answer, body, query = line.split("\t")
        row = safe(
            "memory_store",
            dict(
                title=title,
                content=f"[{answer.strip()}] {body}",
                source="fixture",
                evidence=["fixture"],
            ),
        )
        assert row["ok"]
        queries.append(dict(query=query, budget=320, repeat=True))
    return queries


def codecs(rows):
    import orjson
    import msgspec
    import pydantic_core

    variants = {
        "json_pretty": (lambda x: json.dumps(x, indent=2).encode(), json.loads),
        "json_compact": (
            lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode(),
            json.loads,
        ),
        "pydantic_core": (pydantic_core.to_json, pydantic_core.from_json),
        "orjson": (orjson.dumps, orjson.loads),
        "msgspec_json": (msgspec.json.encode, msgspec.json.decode),
        "msgpack": (msgspec.msgpack.encode, msgspec.msgpack.decode),
    }
    results = {}
    rng = random.Random(48)
    for i in range(ROUNDS + 1):
        for name in rng.sample(list(variants), len(variants)):
            encode, decode = variants[name]
            payloads = [encode(row) for row in rows]
            assert [decode(p) for p in payloads] == rows
            data = results.setdefault(
                name, dict(bytes=mean(map(len, payloads)), roundtrip_us=[])
            )
            start = perf_counter_ns()
            for _ in range(150):
                for row in rows:
                    decode(encode(row))
            elapsed = (perf_counter_ns() - start) / 1000 / 150 / len(rows)
            if i:
                data["roundtrip_us"].append(elapsed)
    return results


async def matrix(queries):
    surface = LocalClient()

    def direct(q):
        return surface.invoke(TOOL, q | dict(limit=4, detail="evidence"))

    rows = [direct(q) for q in queries]
    assert all(r["ok"] for r in rows) and any(r["items"] for r in rows)
    cache = cached_validation()
    rust = cached_validation(True)
    for profile in ("advanced", "compact"):
        schema = ToolSurface(profile).output_schema(TOOL)
        for validate in (cache, rust):
            for row in rows:
                validate(row, schema)
                for invalid in (
                    row | {"items": "invalid"},
                    row | {"ok": "yes"},
                    row | {"items": [{"level": "bad"}]},
                ):
                    try:
                        validate(invalid, schema)
                    except jsonschema.ValidationError:
                        continue
                    raise AssertionError("Invalid response passed validation")
    async with AsyncExitStack() as stack:
        clients = {}
        for mode in (
            "default",
            "dense",
            "cache",
            "cache_dense",
            "compact",
            "compact_cache",
            "cache_rust",
        ):
            cmd = StdioServerParameters(
                command=sys.executable,
                args=["-m", "benchmarks.communication", mode],
                env=dict(
                    os.environ,
                    VEC_MCP_PROFILE="compact"
                    if mode.startswith("compact")
                    else "advanced",
                ),
            )
            streams = await stack.enter_async_context(stdio_client(cmd))
            client = await stack.enter_async_context(ClientSession(*streams))
            await client.initialize()
            await client.list_tools()
            clients[mode] = client
        modes = ["direct", *clients, "cache_both", "rust_both"]
        samples = {m: dict(p50_ms=[], p95_ms=[]) for m in modes}
        rng = random.Random(42)
        for i in range(ROUNDS + 1):
            order = rng.sample(range(len(rows)), len(rows))
            for mode in rng.sample(modes, len(modes)):
                times = []
                sizes = []
                client = clients.get(
                    {"cache_both": "cache", "rust_both": "cache_rust"}.get(mode, mode)
                )
                with patch.object(
                    jsonschema,
                    "validate",
                    {"cache_both": cache, "rust_both": rust}.get(
                        mode, jsonschema.validate
                    ),
                ):
                    for j in order:
                        q = queries[j]
                        args = (
                            q
                            if mode.startswith("compact")
                            else q | dict(limit=4, detail="evidence")
                        )
                        start = perf_counter_ns()
                        if client:
                            result = await client.call_tool(TOOL, args)
                            data = result.structuredContent
                        else:
                            data = direct(q)
                        times.append((perf_counter_ns() - start) / 1e6)
                        assert data == rows[j], (mode, j)
                        if client:
                            assert (
                                not result.isError
                                and json.loads(result.content[0].text) == data
                            )
                            sizes.append(len(result.content[0].text.encode()))
                if i:
                    samples[mode]["p50_ms"].append(median(times))
                    samples[mode]["p95_ms"].append(sorted(times)[-2])
                    if sizes:
                        samples[mode]["text_bytes"] = mean(sizes)
            print("round", i, file=sys.stderr, flush=True)
    return dict(
        versions={
            k: version(k)
            for k in (
                "mcp",
                "jsonschema",
                "orjson",
                "msgspec",
                "pydantic-core",
                "jsonschema-rs",
            )
        },
        queries=len(rows),
        nonempty=sum(bool(r["items"]) for r in rows),
        mcp=samples,
        codecs=codecs(rows),
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if os.getenv("VEC_PROJECT") != "communication" or not os.getenv("VEC_HOME"):
            raise SystemExit("Start the benchmark without arguments")
        server(sys.argv[1])
    else:
        with (
            TemporaryDirectory() as root,
            patch.dict(
                os.environ,
                {
                    **{k: v for k, v in os.environ.items() if not k.startswith("VEC_")},
                    "VEC_HOME": root,
                    "VEC_PROJECT": "communication",
                },
                clear=True,
            ),
        ):
            print(json.dumps(asyncio.run(matrix(fixture())), indent=2))
