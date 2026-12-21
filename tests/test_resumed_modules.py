import os

import pytest

from benchmarks import resumed_modules as pilot


def test_resume_drops_obsolete_without_touching_caller_home(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    for task, (old, new) in pilot.TASKS.items():
        arms = pilot.contexts(task)
        assert arms["resume"].splitlines() == [pilot.RULE, new]
        assert old in arms["full"] and new in arms["full"]
        assert new not in arms["recent"] and old not in arms["recent"]
    assert os.environ["VEC_HOME"] == str(tmp_path)
    assert not list(tmp_path.iterdir())


def test_every_branch_uses_same_first_response(monkeypatch):
    prompts = []
    monkeypatch.setattr(pilot, "preflight", lambda *args: None)
    monkeypatch.setattr(pilot, "TASKS", {"quota": pilot.TASKS["quota"]})

    def chat(model, messages, **kwargs):
        prompts.append(messages[0]["content"])
        return dict(
            message=dict(content=f"candidate-{len(prompts)}"),
            input_tokens=7,
            output_tokens=3,
            done_reason="stop",
        )

    def grade(program, oracle, engine, image):
        assert engine == "bwrap"
        compile(program, "grader", "exec")
        return dict(core=True, integration=False, rule=True)

    monkeypatch.setattr(pilot, "ollama_chat", chat)
    monkeypatch.setattr(pilot, "container_grade", grade)
    rows = list(pilot.run("fake", 17))
    assert len(rows) == 4
    assert all("candidate-1" in p and "candidate-2" not in p for p in prompts[1:])
    assert "candidate" not in str(rows)
    assert not any(r["solved"] for r in rows)


@pytest.mark.skipif(
    os.getenv("VEC_TEST_BWRAP") != "1", reason="requires local Arch Bubblewrap"
)
@pytest.mark.parametrize(
    "task,expressions",
    [
        ("quota", [("2*x", "convert(x)-1"), ("3*x", "convert(x)+7")]),
        (
            "label",
            [
                ("x.lower()", "'old:'+convert(x)"),
                ("x.strip().upper()", "'V2:'+convert(x)"),
            ],
        ),
        ("delay", [("x//60", "convert(x)*10"), ("(x+59)//60", "convert(x)*3")]),
    ],
)
def test_real_module_controls(task, expressions):
    pilot.preflight("bwrap", "")
    for version, (core, app) in enumerate(expressions):
        code = (
            f"def convert(x): return None if x is None else {core}\n"
            "# app.py\nfrom core import convert\n"
            f"def render(x): return None if x is None else {app}"
        )
        assert all(pilot.grade(code, task, version).values())
        assert not pilot.grade(code, task, 1 - version)["integration"]
        assert not pilot.grade(
            code.replace(
                "else " + app, "else " + app.replace("convert(x)", f"({core})")
            ),
            task,
            version,
        )["integration"]


def test_labels_preserve_both_contract_sentences():
    for task in pilot.TASKS:
        plain = pilot.contexts(task)["resume"]
        labeled = pilot.contexts(task, labeled=True)["resume"]
        assert (
            labeled.replace("core.py convert(x): ", "").replace(
                "\napp.py render(x): ", " "
            )
            == plain
        )
