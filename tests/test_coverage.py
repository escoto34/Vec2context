"""Behavioral contracts for the independent Lab ablations."""

import pytest

from benchmarks.coverage_eval import ARMS, replay
from vec2context.progressive import progressive_retrieve
from vec2context.retrieval import tokens
from vec2context.store import dump


@pytest.mark.parametrize("arm", ARMS)
def test_paired_replay(arm):
    coverage, stop = ARMS[arm]
    split, *_ = replay("split", 0, arm)
    assert split["complete"] == coverage
    linked, *_ = replay("linked", 0, arm)
    assert linked["complete"] and linked["calls"] == (2 if stop else 3)
    assert linked["reason"] == ("marginal_stop" if stop else "sufficient")
    exception, *_ = replay("exception", 1, arm)
    assert exception["complete"] and exception["rounds"] == 2


def test_counterexample_is_replay_only():
    assert not replay("exception", 1, "both", lexical=True)[0]["complete"]
    assert replay("exception", 1, "both")[0]["complete"]


def test_coverage_keeps_l0_and_first_hit_under_pressure(monkeypatch):
    rows = [dict(id="rule", level=0, content="Prohibido publicar"),
            dict(id="first", content="Atlas weekday"),
            dict(id="copy", content="Atlas weekday again"),
            dict(id="other", content="Atlas weekend")]
    budget = tokens(dump(rows[:3]))
    monkeypatch.setenv("VEC_PROGRESSIVE_COVERAGE", "on")
    monkeypatch.setenv("VEC_PROGRESSIVE_MARGINAL_STOP", "on")
    def invoke(*_):
        pytest.fail("unexpected read")
    result, trace = progressive_retrieve("Atlas weekday weekend", "Atlas weekday weekend", invoke,
                                         initial_result=dict(ok=True, items=rows), budget=budget)
    assert not trace.abstained
    assert [r["id"] for r in result["items"]] == ["rule", "first", "other"]
    assert tokens(dump(result["items"])) <= budget


def test_coverage_review_and_bad_configuration(monkeypatch):
    def invoke(*_):
        pytest.fail("unexpected read")
    monkeypatch.setenv("VEC_PROGRESSIVE_COVERAGE", "unknown")
    with pytest.raises(ValueError, match="VEC_PROGRESSIVE_COVERAGE"):
        progressive_retrieve("login", "login", invoke)
    initial = dict(ok=True, items=[dict(id="x", review="disputed", content="login")])
    result, trace = progressive_retrieve("login", "login", invoke, initial_result=initial,
                                        coverage=True, marginal_stop=True)
    assert trace.abstained and result["abstained"] and trace.stop_reason == "review_required"
