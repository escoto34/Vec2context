"""Public benchmark consistency checks. No network, generation or grading."""

import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from benchmarks import model_charts, report
from benchmarks.collect import check_models
from benchmarks.model_matrix import MODELS, REGIMES
from benchmarks.readme_chart import compare


def test_incomplete_model_groups_fail_closed():
    with pytest.raises(ValueError, match="Missing model"):
        check_models({}, [])
    with pytest.raises(ValueError, match="distinct"):
        check_models(dict.fromkeys(MODELS), [])
    rows = {
        "native": {"n": 9, "solved": 3, "errors": {}},
        "progressive_host": {"n": 10, "solved": 2, "errors": {}},
    }
    with pytest.raises(ValueError, match="Incomplete"):
        model_charts.pair({"x": {"test": rows}}, "x", "test")


def test_chart_data_and_model_protocol_agree():
    data = report.read("models")
    assert set(data) == set(MODELS) == set(model_charts.MODELS)
    for key, regimes in data.items():
        assert set(regimes) == set(REGIMES) == set(model_charts.REGIMES)
        for name in regimes:
            full, selected = model_charts.pair(data, key, name)
            paired = selected["paired_vs_native"]
            assert paired["n"] == 10
            assert (
                selected["solved"] - full["solved"] == paired["wins"] - paired["losses"]
            )
            assert (
                sum(paired[k] for k in ("wins", "losses", "ties_ok", "ties_fail")) == 10
            )


def test_default_numbers_match_live_fixture(monkeypatch):
    for key in ("VEC_E5_DIR", "VEC_CODE_TERMS", "VEC_MMR", "VEC_ADAPTIVE_CUTOFF"):
        monkeypatch.delenv(key, raising=False)
    full, selected, positive, negative = compare()
    data = report.read("retrieval")["run"]
    assert full[0] == round(data["A"]["tokens"])
    assert selected == (
        round(data["F"]["tokens"]),
        round(data["F"]["recall"] * positive),
        round(data["F"]["abstain"] * negative),
    )


def test_scale_and_recovery_complete():
    scale = report.read("scale")
    for size in (1000, 5000, 10000):
        for mode in ("default", "events", "large"):
            row = scale[f"scale_{size}_{mode}"]
            assert row["notes"] == size and row["samples"] >= 40
            assert 0 < row["memory_search"]["p50_ms"] <= row["memory_search"]["p95_ms"]
    journal = report.read("lab")["journal"]["results"]
    assert sum(v["cases"] for v in journal.values()) == 23
    assert not any(v["failed_positions"] for v in journal.values())


def test_artifacts_valid_and_unique():
    files = list(Path("benchmarks/results").glob("*.json"))
    assert {p.stem for p in files} == {
        "retrieval",
        "controls",
        "lab",
        "scale",
        "models",
        "paired",
        "replays",
        "ablation",
    }
    normalized = set()
    for path in files:
        data = json.loads(path.read_text())
        encoded = json.dumps(data, sort_keys=True)
        assert encoded not in normalized
        normalized.add(encoded)
    for name in ("context", "models", "tasks", "scale", "reader"):
        root = ElementTree.parse(f"docs/{name}.svg").getroot()
        assert root.find("{http://www.w3.org/2000/svg}title").text
