"""Explicit localhost-only reader on the synthetic generative.py fixture."""

import argparse
import json
import random
import time
from pathlib import Path

from benchmarks.coding_runner import endpoint_request
from benchmarks.generative import prepare, read_rows, score


def run(root, model, request=endpoint_request):
    if not model or "cloud" in model.casefold():
        raise ValueError("Use a preinstalled local Ollama model")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    prepare(root)
    rows = list(read_rows(root / "prompts.jsonl").values())
    random.Random(2026).shuffle(rows)
    answers = root / "answers.jsonl"
    with answers.open("x") as output:
        for row in rows:
            start = time.monotonic()
            data = request("http://127.0.0.1:11434/api/chat", None, {
                "model": model, "stream": False, "think": False,
                "options": {"temperature": 0, "num_predict": 64, "seed": 2026},
                "messages": [{"role": "user", "content": row["prompt"]}],
            })
            result = dict(id=row["id"], model=model, answer=data["message"]["content"],
                          latency=time.monotonic()-start, input_tokens=data.get("prompt_eval_count"),
                          output_tokens=data.get("eval_count"), cached_input_tokens=None,
                          finish=data.get("done_reason"))
            print(json.dumps(result), file=output, flush=True)
    return score(root / "labels.jsonl", answers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("model")
    args = parser.parse_args()
    print(json.dumps(run(args.root, args.model), indent=2))
