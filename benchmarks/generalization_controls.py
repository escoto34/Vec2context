"""Reproduce the graph preflight or probe native Gemma tool requests without executing them."""

import argparse
import json
from pathlib import Path
import tempfile

from benchmarks.adaptive_eval import (
    ARMS,
    ALLOWED_TOOLS,
    build_regime_cases,
    ollama_chat,
    populate_scope,
)
from vec2context import safe
from vec2context.preventive import configured_plan
from vec2context.profiles import ToolSurface
from vec2context.retrieval import tokens
from vec2context.store import dump


def graph():
    cases, fixtures, _ = build_regime_cases("small_front")
    output = {}
    for case in cases:
        key = case["id"]
        with (
            tempfile.TemporaryDirectory() as tmp,
            populate_scope(
                Path(tmp), key, fixtures[key], ARMS["lab_host"]["env"]
            ) as ids,
        ):
            plan = configured_plan(case["prompt"], "compact")
            res = safe(
                "context_retrieve",
                dict(
                    query=plan.query,
                    budget=plan.budget,
                    limit=plan.limit,
                    detail="evidence",
                ),
            )
            if not res["ok"]:
                raise RuntimeError("Retrieval failed")
            items = res["items"]
            found = {
                row["id"] for row in items if row.get("summary") or row.get("content")
            }
            output[key] = dict(
                both={ids["main"], ids["boundary"]} <= found,
                estimated_tokens=tokens(dump(items)),
            )
    return output


def tools():
    catalog = [
        dict(
            type="function",
            function=dict(
                name=t["name"],
                description=t["description"],
                parameters=t["inputSchema"],
            ),
        )
        for t in ToolSurface("compact", host_control=False).catalog()
        if t["name"] in ALLOWED_TOOLS
    ]
    output = {"offered": [t["function"]["name"] for t in catalog]}
    for mode, prompt in (
        ("open", "What is the project's deployment port?"),
        (
            "explicit",
            "Call context_retrieve first with query deployment port. Do not answer until you have retrieved the evidence.",
        ),
    ):
        response = ollama_chat(
            "gemma4:e4b",
            [dict(role="user", content=prompt)],
            tools=catalog,
            max_tokens=96,
        )
        output[mode] = dict(
            input=response["input_tokens"],
            output=response["output_tokens"],
            requests=[
                t["function"]["name"] for t in response["message"].get("tool_calls", [])
            ],
        )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tools", action="store_true")
    print(json.dumps(tools() if parser.parse_args().tools else graph(), indent=2))
