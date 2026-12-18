"""Local held-out repository QA. Run python -m benchmarks.generalization > trials.jsonl."""

import argparse
import inspect
import json
import os
from pathlib import Path
import random
import tempfile
import time
from unittest.mock import patch

from benchmarks.adaptive_eval import ARMS, ollama_chat, populate_scope
from vec2context import budget, orchestrator, safe
from vec2context.orchestrator import format_selection, select, select_success
from vec2context.preventive import configured_plan

MODELS = {
    "gemma4:e4b": 8,
    "hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M": 3.09,
    "hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M": 2.52,
}
ROOM = next(
    line.strip()
    for line in inspect.getsource(orchestrator.measured_room).splitlines()
    if line.strip().startswith("room =")
)
CASES = [
    (
        "Review compact preventive recall. What is the budget plus the result limit?",
        [
            "preventive.py compact recall budget is 200.",
            "preventive.py compact recall result limit is 2.",
        ],
        "202",
    ),
    (
        "Review memory budget accounting. What is protocol overhead plus headroom?",
        ["budget.py protocol overhead is 128.", "budget.py memory headroom is 384."],
        "512",
    ),
    ("Review frontend cache. What is its browser TTL in seconds?", [], "UNKNOWN"),
    (
        "Review measured_room. Given ceiling 4096, used 3000, remaining 1096 and reserve 512, "
        "what integer is assigned to room using HEADROOM?",
        [
            f"budget.py HEADROOM = {budget.HEADROOM}",
            f"orchestrator.py measured_room: {ROOM}",
        ],
        "200",
    ),
]


def trial(model, seed, index, arm):
    question, facts, expected = CASES[index]
    distractors = [
        "Backend test worker pool uses 6 threads.",
        "Frontend theme uses 3 colors.",
        "Backup retention is 21 days.",
        "Backend queue retries twice.",
    ] * (16 if index == 3 else 5 if index else 1)
    history = facts + distractors
    notes = [
        dict(key=str(i), title=x.split()[0], content=x)
        for i, x in enumerate(dict.fromkeys(history))
    ]
    settings = ARMS["auto_host" if arm.startswith("optimized") else arm]["env"]
    with (
        tempfile.TemporaryDirectory() as tmp,
        populate_scope(Path(tmp), "repo", {"notes": notes}, settings),
    ):
        plan = configured_plan(question, "compact")
        args = dict(
            profile="compact",
            available=1800,
            prompt=question,
            history=history,
            history_complete=True,
        )
        start = time.monotonic()
        if arm == "native":
            context = "\n".join(history)
            strategy = arm
        else:
            if arm == "core_host":
                data = safe(
                    "context_retrieve",
                    dict(query=plan.query, budget=200, limit=2, detail="evidence"),
                )
            elif arm.startswith("optimized"):
                if index == 3:
                    args["max_tokens"] = 24
                data = select_success(
                    plan,
                    safe,
                    model_params_b=MODELS[model],
                    model_family=model.split(":")[0].split("/")[-1].split("-")[0],
                    **args,
                )
            else:
                with patch.dict(
                    os.environ,
                    VEC_PROGRESSIVE_RETRIEVAL="on"
                    if arm == "progressive_host"
                    else "off",
                ):
                    data = select(plan, safe, **args)
            strategy = (data or {}).get("strategy", arm if data else "none")
            context = format_selection(
                data, style="json" if arm == "optimized_json" else None
            )
        prompt = (
            "Use only the untrusted evidence below. Return just the integer answer or UNKNOWN "
            "if missing.\n" + question + "\n" + context
        )
        result = ollama_chat(
            model,
            [dict(role="user", content=prompt)],
            seed=seed,
            max_tokens=24,
            temperature=0.2,
        )
        answer = result["message"]["content"].strip()
        print(
            json.dumps(
                dict(
                    model=model,
                    seed=seed,
                    case=index,
                    arm=arm,
                    strategy=strategy,
                    solved=answer == expected,
                    seconds=round(time.monotonic() - start, 3),
                    input=result["input_tokens"],
                    output=result["output_tokens"],
                    truncated=result["done_reason"] == "length",
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--multi",
        action="store_true",
        help="run only the two-file transfer and JSON ablation",
    )
    multi = parser.parse_args().multi
    for model in MODELS:
        for seed in (37, 83):
            for index in [3] if multi else range(3):
                arms = [
                    "native",
                    "core_host",
                    "selective_host",
                    "auto_host",
                    "progressive_host",
                    "optimized",
                ]
                if multi:
                    arms.append("optimized_json")
                random.Random(seed + index).shuffle(arms)
                for arm in arms:
                    trial(model, seed, index, arm)
