"""Render model outcomes from archived aggregate runs without running inference."""

import json
from pathlib import Path

MODELS = {
    "minicpm": ("MiniCPM5 2B", "progressive_declarative"),
    "qwen": ("Qwen2.5 3B", "progressive_declarative"),
    "gemma": ("Gemma 4 E4B", "progressive_toon"),
}
FULL, LAB = "#b1c3e3", "#50ecd1"


def label(x, y, text, color="#f3f7fc", size=17, anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}">{text}</text>'


def chart(title, height):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {height}" role="img">',
        f"<title>{title}</title>",
        '<rect width="100%" height="100%" rx="14" fill="#101c30"/>',
        '<g font-family="DejaVu Sans,sans-serif">',
        label(24, 36, title, size=22),
        label(24, 66, "■ Full history", FULL),
        label(184, 66, "■ Vec2context · experimental", LAB),
    ]


def write(name, parts):
    Path(f"docs/{name}.svg").write_text(
        "\n".join([*parts, "</g></svg>", ""]), encoding="utf8"
    )


def near_limit(data):
    parts = chart("94 notes in a 4,096-token window", 336)
    for x, title in [
        (24, "Model"),
        (189, "Mean input tokens"),
        (521, "Median time"),
        (675, "Solved / 10"),
    ]:
        parts.append(label(x, 106, title))
    for row, (model, (name, strategy)) in enumerate(MODELS.items()):
        results = data[model]["near_limit"]
        y = 146 + row * 70
        parts.append(label(24, y + 10, name))
        for mode, color in [("native", FULL), (strategy, LAB)]:
            result = results[mode]
            assert result["n"] == 10
            tokens = round(result["mean_input_tokens"])
            parts.extend(
                [
                    f'<rect x="189" y="{y - 13}" width="{tokens / 14:.2f}" height="14" rx="3" fill="{color}"/>',
                    label(490, y, f"{tokens:,}", color, anchor="end"),
                    label(
                        611, y, f"{result['p50_seconds']:.2f} s", color, anchor="end"
                    ),
                    label(724, y, result["solved"], color, anchor="middle"),
                ]
            )
            y += 24
    write("models", parts)


def outcomes(data):
    parts = chart("Python tasks solved out of ten", 322)
    for i, (name, _) in enumerate(MODELS.values()):
        parts.append(label(345 + 173 * i, 106, name, anchor="middle"))
    for row, (key, title) in enumerate(
        [
            ("small_front", "11 notes · early facts"),
            ("medium_middle", "30 notes · middle"),
            ("near_limit", "94 notes · near limit"),
            ("over_window", "142 notes · overflow"),
            ("contradiction", "22 notes · conflict"),
        ]
    ):
        y = 145 + row * 38
        parts.append(label(24, y, title))
        for i, (model, (_, strategy)) in enumerate(MODELS.items()):
            x = 345 + 173 * i
            if key not in data[model]:
                parts.append(label(x, y, "No run", FULL, 15, "middle"))
                continue
            results = data[model][key]
            a, b = results["native"], results[strategy]
            assert a["n"] == b["n"] == 10
            left = "HTTP" if a["total_input_tokens"] == 0 else a["solved"]
            parts.extend(
                [
                    label(x - 21, y, left, FULL, 18, "end"),
                    label(x, y, "→", "#8299b9", 17, "middle"),
                    label(x + 21, y, b["solved"], LAB, 18),
                ]
            )
    write("tasks", parts)


if __name__ == "__main__":
    data = json.loads(Path("benchmarks/audit-adaptive.json").read_text())[
        "multi_regime_evaluation"
    ]
    near_limit(data)
    outcomes(data)
