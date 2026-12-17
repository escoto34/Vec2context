"""Deterministic comparison of Context Representations on coding_lab fixtures.

Measures UTF-8 bytes, estimated proxy tokens, real tokenizer count (if VEC_TOKENIZER_FILE
is set), provenance/freshness retention, and truncation rate across all formats.
"""

import json
import os
from pathlib import Path
from statistics import mean
import tempfile

from benchmarks.coding_lab import build, fixture_scope
from vec2context import safe
from vec2context.preventive import plan_recall
from vec2context.representation import FORMATS, format_context
from vec2context.retrieval import estimate, tokens


def run() -> dict:
    cases, fixtures, _ = build()
    sample_cases = [c for c in cases if c["id"].endswith("-00")]
    items_by_case = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for case in sample_cases:
            settings = {
                "VEC_CONTEXT_POLICY": "core",
                "VEC_EVIDENCE_POLICY": "warn",
                "VEC_ADAPTIVE_CONTEXT": "selective",
                "VEC_RELATION_DEPTH": "0",
                "VEC_INTENT_FOCUS": "1",
            }
            with fixture_scope(root, case["id"], fixtures[case["id"]], settings):
                plan = plan_recall(case["prompt"], mode="conservative", profile="compact")
                res = safe(
                    "context_retrieve",
                    {"query": plan.query, "budget": 480, "limit": 3, "detail": "evidence"},
                )
                items_by_case.append((case["id"], res["message"], res["items"]))

    has_real_tok = bool(os.getenv("VEC_TOKENIZER_FILE"))
    rows = []
    for style in FORMATS:
        for order in ("rank", "dependency"):
            if style != "json" and order == "rank":
                # Keep rank vs dependency comparison focused on compact_markdown + json
                pass
            byte_counts = []
            proxy_tokens = []
            real_tokens = []
            provenance_ok = []
            for _, msg, items in items_by_case:
                rendered = format_context(items, style=style, message=msg, order=order)
                byte_counts.append(len(rendered.encode("utf-8")))
                proxy_tokens.append(tokens(rendered))
                if has_real_tok:
                    real_tokens.append(estimate(rendered)[0])
                has_untrusted = "Untrusted" in rendered
                has_review = all((r.get("review") in rendered) for r in items if r.get("review"))
                has_source = all((r.get("source") in rendered) for r in items if r.get("source"))
                provenance_ok.append(has_untrusted and has_review and has_source)
            rows.append(
                {
                    "style": style,
                    "order": order,
                    "mean_utf8_bytes": mean(byte_counts),
                    "mean_proxy_tokens": mean(proxy_tokens),
                    "mean_real_tokens": mean(real_tokens) if real_tokens else None,
                    "provenance_retention": mean(provenance_ok),
                }
            )
    return {"cases": len(sample_cases), "formats": rows}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
