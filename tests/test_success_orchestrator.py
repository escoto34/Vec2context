"""Tests for Adaptive Success Orchestrator selectors, Pareto frontier, and LOFO CV."""

import pytest

from vec2context.success_orchestrator import (
    SELECTORS,
    AdaptiveSuccessOrchestrator,
    ContextFeatures,
    evaluate_lofo_selectors,
    extract_features,
    selector_mode,
)


def _synthetic_records():
    records = []
    # Two regimes across 4 families:
    # - Small clean history -> full_history succeeds cheaply.
    # - Over-window / contradictory history -> progressive succeeds, full_history fails.
    families = ["auth", "retry", "page", "release"]
    for fam_idx, fam in enumerate(families):
        for variant in range(4):
            cid_small = f"{fam}-small-{variant}"
            f_small = extract_features(
                f"Implement {fam}_fn(x)",
                available=3000,
                history=["Decision 1", "Decision 2"],
                history_complete=True,
                vault_fits=True,
                stage1_items=[{"id": "a" * 32, "title": fam, "content": f"Implement {fam}_fn rule", "review": "unanchored"}],
            )
            for strat, succ, tok, sec in [
                ("none", False, 120, 1.0),
                ("selective_summary", True, 260, 1.8),
                ("selective_enriched", True, 340, 2.0),
                ("progressive", True, 480, 3.0),
                ("full_history", True, 300, 1.2),
            ]:
                records.append(
                    {
                        "case_id": cid_small,
                        "family": fam,
                        "available": 3000,
                        "strategy": strat,
                        "features": f_small,
                        "success": succ,
                        "total_tokens": tok + fam_idx * 5,
                        "duration_seconds": sec,
                    }
                )

            cid_hard = f"{fam}-hard-{variant}"
            f_hard = extract_features(
                f"Implement {fam}_fn(x)",
                available=2500,
                history=["Old legacy rule"] + ["Distractor"] * 30,
                history_complete=True,
                vault_fits=False,
                contradiction_detected=True,
                stage1_items=[{"id": "b" * 32, "title": "Other", "summary": "Short", "review": "disputed"}],
            )
            for strat, succ, tok, sec in [
                ("none", False, 120, 1.0),
                ("selective_summary", False, 260, 1.8),
                ("selective_enriched", False, 400, 2.2),
                ("progressive", True, 520, 3.2),
                ("full_history", False, 2200, 8.0),
            ]:
                records.append(
                    {
                        "case_id": cid_hard,
                        "family": fam,
                        "available": 2500,
                        "strategy": strat,
                        "features": f_hard,
                        "success": succ,
                        "total_tokens": tok + fam_idx * 5,
                        "duration_seconds": sec,
                    }
                )
    return records


def test_selector_env_validation(monkeypatch):
    assert selector_mode() == "rules"
    for sel in SELECTORS:
        monkeypatch.setenv("VEC_SUCCESS_SELECTOR", sel)
        assert selector_mode() == sel
    monkeypatch.setenv("VEC_SUCCESS_SELECTOR", "bogus")
    with pytest.raises(ValueError):
        selector_mode()


def test_insufficient_data_falls_back_to_rules():
    orch = AdaptiveSuccessOrchestrator("pareto", min_samples=50)
    feats = ContextFeatures(
        room_norm=1.0, history_present=1.0, history_fits=1.0, history_pressure=0.2,
        history_length_norm=0.2, vault_fits=1.0, prompt_complexity=0.2, has_identifiers=1.0,
        stage1_count_norm=0.5, constraint_coverage=0.8, fresh_ratio=1.0, contradiction_risk=0.0,
        position_risk=0.0, model_small=0.0, truncation_risk=0.0,
    )
    decision = orch.select(feats, 3000)
    assert decision.used_fallback is True
    assert decision.strategy == "full_history"
    assert "insufficient_training_data" in decision.fallback_reason


def test_lofo_cv_selectors_learn_out_of_sample():
    records = _synthetic_records()
    summary = evaluate_lofo_selectors(records, group_key="family")
    assert summary["oracle_upper_bound"]["success_rate"] == 1.0
    for sel in ("logistic", "tree", "gbdt", "bandit", "pareto"):
        assert summary[sel]["success_rate"] >= 0.85, (sel, summary[sel])


def test_bandit_serialized_features_and_irrelevant_samples():
    from dataclasses import asdict
    records = _synthetic_records()
    orch = AdaptiveSuccessOrchestrator("bandit")
    orch.fit([dict(strategy="unsupported")] * 1000)
    assert orch.total_samples == 0
    orch.fit([dict(row, features=asdict(row["features"])) for row in records])
    assert orch.total_samples == len(records)
    assert orch.bandit_models


@pytest.mark.parametrize("state", ["policy_unavailable", "disputed", "expired"])
def test_stale_probe_excludes_snapshot_and_history(state):
    from vec2context.success_orchestrator import feasible_strategies
    feats = extract_features("review login", available=2048, history=["prior"], history_complete=True,
                             vault_fits=True, stage1_items=[dict(id="x", review=state)])
    assert not {"full_history", "full_scope"}.intersection(feasible_strategies(feats, 2048))
