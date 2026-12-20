"""Offline analysis of synthetic, single-user-message Ollama token counts."""

import argparse
import json
import math
from statistics import mean

from benchmarks.coding_runner import native_reader_request
from vec2context.retrieval import tokens

MODELS = (
    "hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M",
    "hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M",
    "gemma4:e4b",
)
# Distinct examples in each column. No held-out measurements enter the fit.
EXAMPLES = {
    "en": ("Check the migration before deleting the old database.",
           "Keep daily backups for thirty days unless legal retention applies."),
    "es": ("Revisa la autenticación antes de cambiar la sesión.",
           "La publicación requiere aprobación y pruebas de recuperación."),
    "zh": ("请检查身份验证和会话过期时间。", "部署前必须验证备份，禁止删除历史记录。"),
    "python": ("def valid(x):\n    return x is not None and x > 0",
               "for key, value in cache.items():\n    counts[key] += len(value)"),
    "json": ('{"id":1042,"status":"active","version":3}',
             '{"rules":["audit","read"],"ttl":86400,"enabled":false}'),
    "ids": ("req_37a942f0_1998-12-07T13:05:59Z", "v2.1.0+9c2e14d3/ab_908_1701:502"),
}


def measure(model, request=native_reader_request):
    if model not in MODELS:
        raise ValueError("Use a reviewed local model")
    rows = []
    for split, column, sizes in (("baseline", 0, (1,)), ("fit", 0, (2, 6)), ("test", 1, (1, 4))):
        examples = {"probe": (".",)} if split == "baseline" else EXAMPLES
        for kind, pair in examples.items():
            for size in sizes:
                text = "\n".join([pair[column]] * size)
                response = request(dict(model=model, messages=[dict(role="user", content=text)],
                                        temperature=0, max_tokens=1), capacity=4096)
                actual = response["usage"]["prompt_tokens"]
                if type(actual) is not int or not 0 < actual < 4095:
                    raise ValueError("Missing, invalid or saturated input count")
                rows.append(dict(split=split, kind=kind, repeats=size, bytes=len(text.encode()),
                                 estimate=tokens(text), actual=actual))
    return rows


def evaluate(rows):
    probe, = [r for r in rows if r["split"] == "baseline"]
    overhead = probe["actual"]
    fit = [r for r in rows if r["split"] == "fit"]
    test = [r for r in rows if r["split"] == "test"]
    rate = max(1 / 3, max((r["actual"] - overhead) / r["bytes"] for r in fit))

    def metrics(predict):
        errors = [predict(r) - r["actual"] for r in test]
        return dict(under=sum(e < 0 for e in errors), max_shortfall=max(0, -min(errors)),
                    mae=round(mean(map(abs, errors)), 2), total_error=sum(errors))

    return dict(n=len(test), probe_tokens=overhead, rate=rate,
                text_only=metrics(lambda r: r["estimate"]),
                with_probe=metrics(lambda r: overhead + r["estimate"]),
                fitted=metrics(lambda r: overhead + math.ceil(rate * r["bytes"])),
                byte_bound_candidate=metrics(lambda r: overhead + r["bytes"]))


def replay(model, request=native_reader_request):
    """Replay observed counts, never run inference inside the host callback."""
    from unittest.mock import patch
    from vec2context.orchestrator import format_selection, history_selection
    import os

    if model not in MODELS:
        raise ValueError("Use a reviewed local model")
    results = []
    with patch.dict(os.environ, VEC_ADAPTIVE_CONTEXT="auto", VEC_CONTEXT_POLICY="off",
                    VEC_EVIDENCE_POLICY="off"):
        for kind, pair in EXAMPLES.items():
            history = [pair[1]] * 10
            text = format_selection(history_selection(history, 4096))
            if not text:
                raise ValueError("Invalid fixture")
            response = request(dict(model=model, messages=[dict(role="user", content=text)],
                                    temperature=0, max_tokens=1), capacity=4096)
            actual = response["usage"]["prompt_tokens"]
            if type(actual) is not int or not 0 < actual < 4095:
                raise ValueError("Invalid history count")

            def counter(rendered):
                if rendered != text:
                    raise ValueError("Mismatched history")
                return actual

            for room in (384, 512):
                base = history_selection(history, room)
                counted = history_selection(history, room, count_history=counter)
                results.append(dict(kind=kind, available=room, actual=actual,
                                    base=bool(base), counted=bool(counted)))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    model = args.model
    if args.history:
        print(json.dumps(replay(model), indent=2))
        raise SystemExit
    rows = measure(model)
    print(json.dumps(dict(model=model, rows=rows, summary=evaluate(rows)), indent=2))
