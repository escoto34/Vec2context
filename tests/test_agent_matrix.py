"""Contract tests only; the results below are synthetic, not LLM measurements."""

import pytest

from benchmarks.agent_matrix import prepare, score


def matrix():
    cases = [dict(id="auth", prompt="Implement login", history=["Record session policy"],
                  fixture="auth-project", checks=["tests", "architecture"])]
    return prepare(cases, ["small", "large"], ["native", "lab", "minus_graph"], 2, 17)


def results(design):
    return [dict(id=x["id"], status="completed", checks={c: True for c in x["checks"]},
                 input_tokens=100 if x["arm"] == "native" else 60, output_tokens=20,
                 cached_input_tokens=0, tool_errors=0, duration_seconds=1) for x in design]


def test_paired_randomized_and_blind():
    runner, grader, design = matrix()
    assert len(runner) == len(grader) == len(design) == 12
    assert runner == matrix()[0]
    assert all("checks" not in row and "arm" not in row for row in runner)
    assert all("model" not in row and "configuration" not in row for row in grader)
    assert {x["id"] for x in runner} == {x["id"] for x in design}
    summary = score(design, results(design))
    for model in ("small", "large"):
        assert summary[model]["lab"]["success_rate"] == 1
        assert summary[model]["lab"]["paired"]["native"]["input_token_savings"] == .4


def test_missing_or_fabricated_usage_rejected():
    _, _, design = matrix()
    measured = results(design)
    with pytest.raises(ValueError):
        score(design, measured[:-1])
    measured[0]["input_tokens"] = -1
    with pytest.raises(ValueError):
        score(design, measured)
    measured[0]["input_tokens"] = None
    measured[0]["cached_input_tokens"] = None
    summary = score(design, measured)
    first = design[0]
    assert summary[first["model"]][first["arm"]]["measurement_coverage"]["input_tokens"] == 1
    assert summary[first["model"]]["lab"]["paired"]["native"]["input_token_savings"] is None


def test_failures_are_counted_not_dropped():
    _, _, design = matrix()
    measured = results(design)
    selected = next(x for x in design if x["model"] == "small" and x["arm"] == "lab")
    next(x for x in measured if x["id"] == selected["id"])["status"] = "timeout"
    summary = score(design, measured)
    assert summary["small"]["lab"]["success_rate"] == .5
    assert summary["small"]["lab"]["paired"]["native"]["success_losses"] == 1


def test_empty_core_and_focus_controls():
    case = dict(id="task", prompt="Review policy", history=["unseen prior decision"],
                fixture="sample", checks=["result"])
    trials, _, design = prepare([case], ["small"], ["empty", "core", "focus"], 1, 42)
    rows = {row["id"]: row for row in trials}
    cases = {row["arm"]: rows[row["id"]] for row in design}
    assert cases["empty"]["history"] == []
    assert not cases["empty"]["configuration"]["mcp"]
    assert cases["core"]["configuration"]["env"]["VEC_CONTEXT_POLICY"] == "core"
    assert cases["focus"]["configuration"]["env"]["VEC_INTENT_FOCUS"] == "1"
    measured = results(design)
    measured[0]["status"] = "error"
    result = score(design, measured)["small"]["empty"]
    assert result["p99_seconds"] == 1
    assert result["errors"] == 1
