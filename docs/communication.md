# Communication costs in local retrieval

[Measurements](../benchmarks/communication-results.json) · [MCP harness](../benchmarks/communication.py) · [Reader harness](../benchmarks/communication_reader.py)

**Server-side validator reuse** reduced median latency by 43.4% for the advanced profile and 36.3% for the compact profile against the SDK validation path. The same Python client validated every response. JSON encoding took microseconds. The server-side validation libraries have overlapping timing ranges. [Configure MCP or embed the Python client](setup.md#tune-mcp-for-your-client).

The main matrix includes 1,680 timed operations with 23 nonempty results per 24 queries and no result mismatches. These figures cover a warm 24-note project on a shared Linux host with 12 logical CPUs. Large-vault indexing and inference can dominate total time.

## What reaches the model

A synthetic project contains 24 programming notes. Two local models each answered 24 related and five unrelated questions in three formats. The test rotates presentation order and sends a single user message per call, with temperature zero, seed 2026, a 4,096-token window and at most 64 output tokens. Counts include the prompt and model template. Each response is scored once by normalized exact match. None reached the output cap.

| Model | Text | Mean input tokens | Correct / 29 | Answerable / 24 | Unrelated / 5 |
| --- | --- | ---: | ---: | ---: | ---: |
| MiniCPM5 2B Q4 | SDK-style JSON | 201.8 | 5 | 0 | 5 |
| MiniCPM5 2B Q4 | Compact JSON | 160.9 | 5 | 0 | 5 |
| MiniCPM5 2B Q4 | Declarative | 129.7 | 7 | 2 | 5 |
| Qwen2.5 Supercoder 3B Q5 | SDK-style JSON | 201.1 | 13 | 9 | 4 |
| Qwen2.5 Supercoder 3B Q5 | Compact JSON | 159.6 | 11 | 7 | 4 |
| Qwen2.5 Supercoder 3B Q5 | Declarative | 117.6 | 18 | 13 | 5 |

The two JSON formats contain the same fields. The declarative representation selects fields, omits IDs, labels content and adds an untrusted-data warning. The experiment changes several factors together. A host can render this view for reading while retaining full structured data for tool calls, source checks and follow-up reads. Preserve warnings and check whether the client forwards both representations. The small development fixture and generated record IDs limit generalization. Test independent projects and provenance-dependent tasks before adopting a default.

## Time spent on a retrieval

The Python MCP client uses one persistent local stdio server per configuration. Seven measured rounds follow one warm-up. Each round shuffles conditions and runs the same 24 queries in matched order, serially. Every arm requests up to four evidence cards under a 320-token budget. The compact profile fixes that limit and detail level. Measurements exclude startup, tool discovery and generation. The harness checks structured results against the in-process API and parses the text copy for equality after timing. All arms use the same synthetic vault.

Median of seven batch percentiles, with the range of batch medians in parentheses. The p95 uses the 23rd sorted value in each batch.

| Configuration | p50 ms (range) | p95 ms |
| --- | ---: | ---: |
| LocalClient in process | 1.312 (1.247–1.412) | 1.717 |
| Advanced, SDK baseline | 48.563 (47.817–52.078) | 55.834 |
| Advanced, SDK with compact JSON | 49.587 (48.383–50.748) | 58.276 |
| Advanced, server validator reused | 27.479 (26.519–29.312) | 32.806 |
| Advanced, server reuse and compact JSON | 26.554 (25.978–27.739) | 32.215 |
| Compact profile, SDK baseline | 11.875 (11.438–12.439) | 13.779 |
| Compact profile, server validator reused | 7.570 (7.309–9.349) | 10.860 |
| Advanced, experimental Rust validator on server | 26.784 (25.702–28.493) | 30.105 |
| Advanced, experimental client reuse with Python server | 3.105 (2.849–3.592) | 4.063 |
| Advanced, experimental Rust validators on both sides | 2.668 (2.333–3.342) | 3.252 |

## Serialization alone

Each round encodes and decodes 24 results 150 times per codec. Every decoded payload matches the original object. Bytes cover one result, excluding the RPC envelope and its second representation. MessagePack is an isolated binary control.

| Codec | Mean bytes | Encode and decode µs per result (range) |
| --- | ---: | ---: |
| json_compact | 366.0 | 8.732 (8.636–10.396) |
| json_pretty | 473.6 | 19.667 (19.206–20.297) |
| msgpack | 317.9 | 1.222 (1.206–1.274) |
| msgspec_json | 366.0 | 1.514 (1.470–1.599) |
| orjson | 366.0 | 1.477 (1.430–1.493) |
| pydantic_core | 366.0 | 2.541 (2.492–4.125) |

The [MCP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) uses JSON-RPC. Keep the [structured result and serialized JSON text](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) for interoperability. The reader experiment belongs in the host after MCP decoding.

The SDK checks the schema on each side. A separate profile of 24 advanced output validations spent 1.595 of 1.601 profiled seconds in schema checking. These instrumented times describe the validator alone. The [jsonschema documentation](https://python-jsonschema.readthedocs.io/en/stable/validate/) describes reusing a validator for a known schema.

The server validates each response with a per-tool validator bound to the fixed catalog for that server. Restarting the server rebuilds the catalog. Tests reject invalid types in the result, list and nested item. The SDK controls delegate validation and normalization to the SDK. The Rust and client-side substitutions run only inside disposable benchmark processes. Client-side gains require control over the client. The compact profile exposes five tools and accepts fewer options.

## Reproduce on Linux

Run in a checkout with uv. The final command requires the two local Ollama tags listed in the measurements. All inputs are synthetic. The optional libraries are isolated from the installed project.

```bash
uv sync --locked --extra dense
work=$(mktemp -d)
export VEC_HOME="$work/vault"
uv pip install --target "$work/codecs" msgspec==0.23.0 orjson==3.13.0 jsonschema-rs==0.68.0
PYTHONPATH="$work/codecs" .venv/bin/python -m benchmarks.communication > "$work/transport.json"
.venv/bin/python -m benchmarks.communication_reader > "$work/reader.json"
```
