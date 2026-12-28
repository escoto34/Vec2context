"""Render the README from validated local aggregates without invoking a model."""

from html import escape
import json
from pathlib import Path

MODELS = {"minicpm": "MiniCPM5 2B", "qwen": "Qwen2.5 3B", "gemma": "Gemma 4 E4B"}
REGIMES = {
    "small_front": "11 notes · early",
    "coding_middle": "11 notes · middle",
    "contradiction": "22 notes · conflict",
    "medium_middle": "30 notes · middle",
    "near_limit": "94 notes · near limit",
    "over_window": "142 notes · overflow",
}
FULL, LAB, WHITE, MUTED = "#bbccea", "#51e6cb", "#f4f8ff", "#b3c5dc"
DATA = Path("benchmarks/results")


def label(x, y, text, color=WHITE, size=17, anchor="start", bold=False):
    weight = 700 if bold else 400
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(text))}</text>'


def rect(x, y, w, h, color, r=3):
    return (
        f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" rx="{r}" fill="{color}"/>'
    )


def chart(title, height, legend=("Full history", "Vec2context · experimental")):
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 {height}" role="img">',
        f"<title>{escape(title)}</title>",
        rect(0, 0, 850, height, "#101c30", 16),
        '<g font-family="DejaVu Sans,sans-serif">',
        label(27, 39, title, size=23, bold=True),
    ]
    for i, (text, color) in enumerate(zip(legend, (FULL, LAB), strict=True)):
        x = 28 + i * 210
        parts.extend([rect(x, 59, 12, 12, color), label(x + 21, 71, text, color, 16)])
    return parts


def write(name, parts):
    Path(f"docs/{name}.svg").write_text(
        "\n".join([*parts, "</g></svg>", ""]), encoding="utf8"
    )


def pair(data, model, regime):
    results = data[model][regime]
    rows = results["native"], results["progressive_host"]
    for row in rows:
        errors = sum(row["errors"].values())
        if row["n"] != 10 or not 0 <= row["solved"] <= 10 - errors:
            raise ValueError(f"Incomplete comparison for {model}/{regime}")
    return rows


def near_limit(data):
    parts = chart("94 notes in a 4,096-token window", 377)
    for x, title in [
        (28, "Model"),
        (207, "Mean input tokens"),
        (550, "Median time"),
        (705, "Solved / 10"),
    ]:
        parts.append(label(x, 111, title, MUTED, 16))
    for i, (model, name) in enumerate(MODELS.items()):
        a, b = pair(data, model, "near_limit")
        top = 132 + i * 79
        parts.extend(
            [
                rect(20, top - 6, 810, 1, "#30415a", 0),
                label(28, top + 32, name, size=18, bold=True),
            ]
        )
        for row, color, y in [(a, FULL, top + 18), (b, LAB, top + 46)]:
            if row["errors"] or not row["total_input_tokens"]:
                raise ValueError("Near-limit chart requires all requests to complete")
            tokens = row["mean_input_tokens"]
            parts.extend(
                [
                    rect(207, y - 13, 222, 14, "#273852"),
                    rect(207, y - 13, 222 * tokens / 4096, 14, color),
                    label(510, y, f"{tokens:,.0f}", color, 17, "end"),
                    label(647, y, f"{row['p50_seconds']:.2f} s", color, 17, "end"),
                    label(756, y, row["solved"], color, 18, "middle", True),
                ]
            )
    write("models", parts)


def outcomes(data):
    parts = chart("Python tasks solved out of ten", 401)
    for i, name in enumerate(MODELS.values()):
        parts.append(
            label(350 + 186 * i, 114, name, size=17, anchor="middle", bold=True)
        )
    for j, (key, title) in enumerate(REGIMES.items()):
        y = 153 + j * 38
        if j % 2 == 0:
            parts.append(rect(18, y - 24, 814, 34, "#1b2a41", 6))
        parts.append(label(28, y, title))
        for i, model in enumerate(MODELS):
            x = 350 + 186 * i
            a, b = pair(data, model, key)
            for row, dx, color in ((a, -26, FULL), (b, 26, LAB)):
                errors = sum(row["errors"].values())
                value = (
                    "—"
                    if errors == 10
                    else str(row["solved"]) + ("*" if errors else "")
                )
                parts.append(label(x + dx, y, value, color, 18, "middle", True))
            parts.append(label(x, y, "→", MUTED, 17, "middle"))
    parts.append(
        label(
            28,
            382,
            "—  No completed requests     *  Includes failed requests",
            MUTED,
            14,
        )
    )
    write("tasks", parts)


def reader(data):
    parts = chart(
        "Exact answers on 29 programming questions",
        310,
        ("Full history", "Default search"),
    )
    muted = "#f5bb75"
    parts.extend([rect(460, 59, 12, 12, muted), label(481, 71, "No notes", muted, 16)])
    for i, (key, title) in enumerate(MODELS.items()):
        y = 100 + i * 70
        parts.append(label(28, y + 27, title, size=18, bold=True))
        for j, (arm, color) in enumerate(
            (("full", FULL), ("hybrid", LAB), ("none", muted))
        ):
            r = data[key]["reader"][arm]
            if r["count"] != 29:
                raise ValueError("Incomplete reader condition")
            hits = round(29 * r["exact_match"])
            top = y + 19 * j
            parts.extend(
                [
                    rect(210, top, 522, 12, "#273852"),
                    rect(210, top, hits * 18, 12, color),
                    label(793, top + 12, hits, color, 16, "end", True),
                ]
            )
    write("reader", parts)


def scale(data):
    parts = chart(
        "Search latency as project history grows",
        355,
        ("Default search", "Linux events + large cache"),
    )
    for x, title in [
        (28, "Notes"),
        (196, "Median per search"),
        (604, "p50"),
        (744, "p95"),
    ]:
        parts.append(label(x, 111, title, MUTED, 16))
    maximum = max(r["memory_search"]["p50_ms"] for r in data.values())
    for i, n in enumerate((1000, 5000, 10000)):
        y = 149 + i * 73
        parts.append(label(28, y + 12, f"{n:,}", size=19, bold=True))
        for name, color, dy in (("default", FULL, 0), ("large", LAB, 26)):
            r = data[f"scale_{n}_{name}"]
            if r["notes"] != n or r["watching"] != (name == "large"):
                raise ValueError("Unexpected scale or inactive event watcher")
            metrics = r["memory_search"]
            parts.extend(
                [
                    rect(196, y + dy - 13, 340, 14, "#273852"),
                    rect(
                        196, y + dy - 13, 340 * metrics["p50_ms"] / maximum, 14, color
                    ),
                ]
            )
            for x, key in [(664, "p50_ms"), (810, "p95_ms")]:
                parts.append(
                    label(x, y + dy, f"{metrics[key]:.2f} ms", color, 16, "end")
                )
    write("scale", parts)


if __name__ == "__main__":
    data = json.loads((DATA / "models.json").read_text())
    near_limit(data)
    outcomes(data)
    reader(json.loads((DATA / "replays.json").read_text()))
    scale(json.loads((DATA / "scale.json").read_text()))
