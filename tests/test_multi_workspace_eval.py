"""Automated verification for Issue #25: N>=5 multi-workspace evaluation & domain neutrality."""

from __future__ import annotations

from pathlib import Path

from avengers.app import AvengersPlatform
from avengers.evaluation.benchmark import run_multi_workspace_evaluation


def test_n5_multi_workspace_evaluation_proves_domain_neutrality_and_budget_gate(
    tmp_path: Path,
) -> None:
    platform = AvengersPlatform(tmp_path / "multi_ws_eval.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        res = run_multi_workspace_evaluation(platform, owner)
        assert res["scenarios_completed"] == 5
        assert res["domain_neutrality_verified"] is True
        assert res["cross_workspace_isolation_blocked"] is True
        assert res["defects_injected"] == 2
        assert res["defects_caught"] == 2
        assert res["defect_catch_rate_pct"] == 100
        assert res["n5_budget_review_eligible"] is True
        assert res["fact_checker_composite_score"] == 100
        assert res["virtual_trial_balances"] == {"marvel_media": 0, "generic_business": 0}
        assert res["total_actual_cost_micros"] == 0
        assert res["audit_chain_valid"] is True
        assert res["subprocess_sandbox_enabled"] is True
    finally:
        platform.close()
