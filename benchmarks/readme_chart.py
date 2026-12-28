"""Render the fixed programming fixture comparison used in README.md."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from statistics import mean

from benchmarks.run import inputs
from vec2context.retrieval import Index, tokens


def compare():
    docs, cases = inputs()
    full = [
        dict(id=d["id"], title=d["title"], level=d["level"], summary=d["content"])
        for d in docs.values()
    ]
    with closing(sqlite3.connect(":memory:")) as db:
        index = Index(db)
        index.put_many(docs.values())
        selected = [index.search(q) for q, _, _ in cases]

    def measure(results):
        pairs = list(zip(cases, results, strict=True))
        return (
            round(
                mean(tokens(json.dumps(rows, ensure_ascii=False)) for rows in results)
            ),
            sum(
                bool(ids.intersection(r["id"] for r in rows))
                for (_, ids, _), rows in pairs
                if ids
            ),
            sum(not rows for (_, ids, _), rows in pairs if not ids),
        )

    positives = sum(bool(ids) for _, ids, _ in cases)
    return (
        measure([full] * len(cases)),
        measure(selected),
        positives,
        len(cases) - positives,
    )


def render(full, selected, positives, negatives):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 390" role="img">',
        "<title>Default search on 29 synthetic programming queries</title>",
        '<rect width="720" height="390" rx="12" fill="#101c30"/>',
        '<g font-family="DejaVu Sans,sans-serif" font-size="16" fill="#f4f7fc">',
    ]
    for i, (title, maximum) in enumerate(
        [
            ("Estimated tokens per query · mean", max(full[0], selected[0])),
            ("Queries with the expected note in context", positives),
            ("Unrelated queries with empty context", negatives),
        ]
    ):
        top = 33 + i * 126
        parts.append(f'<text x="24" y="{top}" font-weight="bold">{title}</text>')
        for n, (name, color, value) in enumerate(
            [
                ("Full history", "#bbccea", full[i]),
                ("Vec2context", "#51e6cb", selected[i]),
            ]
        ):
            y = top + 34 + n * 33
            label = f"{value:,}" if not i else f"{value} / {maximum}"
            parts.extend(
                [
                    f'<text x="24" y="{y}">{name}</text>',
                    f'<rect x="154" y="{y - 15}" width="448" height="18" rx="4" fill="#283950"/>',
                    f'<rect x="154" y="{y - 15}" width="{448 * value / maximum:.1f}" height="18" rx="4" fill="{color}"/>',
                    f'<text x="693" y="{y}" text-anchor="end">{label}</text>',
                ]
            )
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    if os.getenv("VEC_E5_DIR"):
        raise SystemExit("Use the default hash backend for this chart")
    Path("docs/context.svg").write_text(render(*compare()), encoding="utf-8")
