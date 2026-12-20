import pytest

from benchmarks.token_calibration import MODELS, evaluate, measure, replay


def test_separate_fit_and_test():
    def request(payload, *, capacity):
        assert capacity == 4096 and payload["max_tokens"] == 1
        return {"usage": {"prompt_tokens": 100}}

    rows = measure(MODELS[0], request)
    assert len(rows) == 25
    first = evaluate(rows)
    rows[-1]["actual"] = 1000
    second = evaluate(rows)
    assert first["rate"] == second["rate"]
    assert second["fitted"]["under"] == 1
    assert all(r["counted"] for r in replay(MODELS[0], request))


@pytest.mark.parametrize("run", [measure, replay])
def test_invalid_counts(run):
    with pytest.raises(ValueError):
        run("cloud")
    with pytest.raises(ValueError):
        run(MODELS[0], lambda *a, **kw: {"usage": {"prompt_tokens": None}})


def test_saved_pilot_replays_without_ollama():
    import json
    from pathlib import Path

    path = Path(__file__).parents[1] / "benchmarks" / "audit-token-calibration.json"
    for run in json.loads(path.read_text())["results"]:
        counts = iter([r["actual"] for r in run["rows"]] +
                      [r["actual"] for r in run["history"][::2]])

        def request(*args, **kwargs):
            return {"usage": {"prompt_tokens": next(counts)}}

        rows = measure(run["model"], request)
        assert rows == run["rows"]
        assert evaluate(rows) == run["summary"]
        assert replay(run["model"], request) == run["history"]
