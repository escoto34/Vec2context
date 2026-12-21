import os

import pytest

from benchmarks import prior_code as pilot


def test_paired_prompts():
    rows = list(pilot.prompts(17))
    assert rows == list(pilot.prompts(17))
    assert len(rows) == 9
    for task, (old, new) in pilot.TASKS.items():
        arms = {a: p for t, a, p in rows if t == task}
        assert set(arms) == {"correct", "broken", "omitted"}
        for arm in ("correct", "broken"):
            source = pilot.prior(task, arm == "broken")
            assert source in arms[arm]
            assert arms[arm].replace(source, "") == arms["omitted"]
        assert old not in arms["omitted"]
        assert new in arms["omitted"]


@pytest.mark.parametrize("correct", [True, False])
def test_diagnostic_is_separate_from_success(monkeypatch, correct):
    monkeypatch.setattr(pilot, "preflight", lambda *args: None)
    monkeypatch.setattr(pilot, "controls", lambda: None)
    monkeypatch.setattr(pilot, "prompts", lambda seed: [("delay", "broken", "input")])
    monkeypatch.setattr(
        pilot,
        "ollama_chat",
        lambda *args, **kwargs: dict(
            message=dict(content="private code"),
            input_tokens=1,
            output_tokens=3,
            done_reason="stop",
        ),
    )
    monkeypatch.setattr(
        pilot,
        "grade",
        lambda *args, **kwargs: dict(
            core=correct, rule=True, integration=True, core_returns_final=not correct
        ),
    )
    (row,) = pilot.run("test", 17)
    assert row["solved"] == correct
    assert row["core_returns_final"] != correct
    assert "private code" not in str(row)


@pytest.mark.skipif(
    os.getenv("VEC_TEST_BWRAP") != "1", reason="requires local Arch Bubblewrap"
)
def test_prior_controls():
    pilot.controls()


def test_feedback_only_extends_broken_prompt():
    broken = {t: p for t, a, p in pilot.prompts(17) if a == "broken"}
    rows = list(pilot.feedback_prompts(17))
    assert len(rows) == len(broken)
    for task, arm, prompt in rows:
        assert arm == "feedback"
        assert prompt.startswith(broken[task] + "\nPrior test report:")
