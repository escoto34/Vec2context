import pytest

from benchmarks import hidden_repairs as repairs


@pytest.mark.parametrize("seed", [17, 83])
def test_paired_contracts(seed):
    rows = list(repairs.prompts(seed))
    assert rows == list(repairs.prompts(seed))
    assert len(rows) == 4 * len(repairs.TASKS)
    for name, (_, _, _, spec) in repairs.TASKS.items():
        group = [(arm, hit, prompt) for n, arm, hit, prompt in rows if n == name]
        assert {arm for arm, _, _ in group} == {"empty", "recent", "F", "full"}
        assert len({p.split("Repair the following")[-1] for _, _, p in group}) == 1
        for arm, hit, prompt in group:
            assert hit == (arm in ("F", "full"))
            assert (spec in prompt) == hit
            assert "65536" not in prompt
        groups = repairs.oracle(name)["groups"]
        assert groups["basic"] and groups["edge"]


def test_grade_after_generation_does_not_save_source(monkeypatch):
    events = []
    monkeypatch.setattr(repairs, "preflight", lambda *args: None)
    monkeypatch.setattr(
        repairs, "prompts", lambda seed: [("example", "F", True, "task")]
    )

    def chat(model, messages, **kwargs):
        assert messages == [{"role": "user", "content": "task"}]
        events.append("chat")
        return dict(
            message=dict(content="private output"),
            input_tokens=4,
            output_tokens=3,
            done_reason="length",
        )

    def grade(code, oracle, engine, image):
        assert engine == "bwrap"
        assert code == "private output"
        events.append("grade")
        return {"basic": True, "edge": False}

    monkeypatch.setattr(repairs, "ollama_chat", chat)
    monkeypatch.setattr(repairs, "oracle", lambda name: events.append("oracle"))
    monkeypatch.setattr(repairs, "container_grade", grade)
    (row,) = repairs.run("test", 17)
    assert events == ["chat", "oracle", "grade"]
    assert not row["solved"]
    assert "private output" not in str(row)


def test_retrieval_probe_pairs_requests_and_symbols():
    rows = list(repairs.retrieval_probe())
    assert len(rows) == 4 * len(repairs.TASKS)
    for name in repairs.TASKS:
        for seed in (17, 83):
            pair = {
                r["query"]: r["hit"]
                for r in rows
                if r["seed"] == seed and r["task"] == name
            }
            assert set(pair) == {"request", "symbol"}
            assert pair["symbol"]


@pytest.mark.parametrize("passed", [False, True])
def test_controls_reject_indiscriminate_grader(monkeypatch, passed):
    monkeypatch.setattr(repairs, "preflight", lambda *args: None)
    monkeypatch.setattr(
        repairs, "container_grade", lambda *args: {"basic": passed, "edge": passed}
    )
    with pytest.raises(RuntimeError, match="Invalid grader controls"):
        list(repairs.controls())
