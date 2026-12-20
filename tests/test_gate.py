from benchmarks import gate


def test_gate_accepts_good_report_and_flags_regression():
    good = {
        "B": {"recall": 0.9167, "mrr": 0.9167, "abstain": 0.8, "tokens": 117.17},
        "F": {"recall": 0.9167, "mrr": 0.9167, "abstain": 0.8, "tokens": 70.9},
    }
    assert gate.check(good) == []
    bad = {
        "B": {"recall": 0.80, "mrr": 0.9167, "abstain": 0.8, "tokens": 117.17},
        "F": {"recall": 0.9167, "mrr": 0.9167, "abstain": 0.8, "tokens": 200.0},
    }
    failures = gate.check(bad)
    assert any("B.recall" in f for f in failures)
    assert any("F.tokens" in f for f in failures)


def test_gate_fails_closed(monkeypatch):
    assert gate.check({"F": {"recall": float("nan")}, "B": None})
    assert gate.check({"progressive": {"cases": 99}}, gate.PROGRESSIVE)
    monkeypatch.setattr(gate, "run_one", lambda _: {"status": "failed"})
    assert gate.main() == 1
