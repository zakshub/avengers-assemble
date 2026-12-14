"""Real live Google Gemini API integration tests across all 4 MVP agents (Phase 6).

Requires:
  - GEMINI_API_KEY configured in environment (or local gitignored `.env`)
  - AVENGERS_RUN_LIVE_GEMINI_TESTS=1

NEVER mocks Google Gemini responses. Executes real HTTP calls to
`https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent`
strictly under the Free Tier ($0.00) and verifies all 10 Phase 6 requirements.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from avengers.app import AvengersPlatform
from avengers.errors import ProviderAuthError, ProviderUnavailableError
from avengers.gateway.gemini import (
    DEFAULT_GEMINI_ROLE_MODELS,
    GeminiWorkforceConfig,
    load_local_env_file,
)
from avengers.gateway.providers import GeminiProviderAdapter
from avengers.gateway.router import ModelRequest
from avengers.models import ExecutionMode
from avengers.workflows import run_gemini_workforce_workflow

load_local_env_file()
_LIVE_ENABLED = os.environ.get("AVENGERS_RUN_LIVE_GEMINI_TESTS", "").strip() == "1" and bool(
    os.environ.get("GEMINI_API_KEY", "").strip()
)

pytestmark = pytest.mark.skipif(
    not _LIVE_ENABLED,
    reason="Live Gemini API tests require GEMINI_API_KEY and AVENGERS_RUN_LIVE_GEMINI_TESTS=1",
)


def test_live_gemini_four_agent_workforce_end_to_end(tmp_path: Path) -> None:
    """Execute real Google Gemini API requests across all 4 MVP agents under Free Tier ($0.00)."""
    api_key = os.environ["GEMINI_API_KEY"].strip()
    assert api_key, "GEMINI_API_KEY must be loaded from secure environment"

    cfg = GeminiWorkforceConfig.from_env()
    assert cfg.provider == "gemini"
    assert cfg.billing_tier == "free_tier"
    assert cfg.paid_billing_enabled is False

    platform = AvengersPlatform(tmp_path / "gemini_live.sqlite3", gemini_config=cfg)
    try:
        owner = platform.bootstrap_owner()
        result = run_gemini_workforce_workflow(
            platform,
            owner,
            workspace_slug="marvel-gemini-live-verification",
        )

        # 1-5. All 4 agents completed real Gemini API calls with real responses & model IDs
        assert result["provider"] == "gemini"
        assert result["billing_tier"] == "free_tier"
        assert result["fact_check_verdict"] == "pass"
        for role_id in ("orchestrator", "market_researcher", "specialist_analyst", "fact_checker"):
            tel = result["agent_runs"][role_id]
            assert tel["provider"] == "gemini"
            assert tel["model"] == cfg.model_for_role(role_id)
            assert tel["model_version"].startswith("gemini-")
            assert tel["input_tokens"] > 0
            assert tel["output_tokens"] > 0
            assert tel["total_tokens"] > 0
            assert tel["actual_cost_micros"] == 0

        # 6-7. Token usage and actual cost recorded separately from virtual credits
        assert result["token_usage"]["run_count"] == 4
        assert result["token_usage"]["input_tokens"] > 0
        assert result["token_usage"]["output_tokens"] > 0
        assert result["token_usage"]["total_tokens"] > 0
        assert result["actual_cost_micros"] == 0
        assert result["virtual_trial_balance"] == 0

        # 9. Verify NO other AI provider was called
        runs = platform.gateway.list_runs(result["workspace_id"])
        assert len(runs) == 4
        assert all(r["provider"] == "gemini" for r in runs)
        assert all(r["status"] == "succeeded" for r in runs)
        cost_entries = platform.actual_costs.list_entries(result["workspace_id"])
        assert len(cost_entries) == 4
        assert all(c["provider"] == "gemini" for c in cost_entries)
        assert all(c["amount_micros"] == 0 for c in cost_entries)

        # 10. Audit chain integrity & zero secret leakage anywhere in persisted DB/audit/output
        assert result["audit_chain_valid"] is True
        events = platform.audit.list_events(limit=500)
        assert api_key not in json.dumps(events)
        assert api_key not in json.dumps(result)
        assert api_key not in json.dumps(cost_entries)
        assert api_key not in json.dumps(runs)
    finally:
        platform.close()


def test_live_gemini_failed_requests_are_reported_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify real failed requests (nonexistent model & invalid key) raise typed errors cleanly."""
    real_key = os.environ["GEMINI_API_KEY"].strip()
    adapter = GeminiProviderAdapter(timeout_seconds=30.0, billing_tier="free_tier")

    # 1. Unavailable / nonexistent Gemini model returns ProviderUnavailableError (HTTP 404)
    with pytest.raises(ProviderUnavailableError) as bad_model_exc:
        adapter.invoke(
            ModelRequest(
                workspace_id="ws_live_err",
                task_id=None,
                role_id="market_researcher",
                operation="research.gather",
                payload={"stored_evidence": []},
                provider="gemini",
                model="gemini-nonexistent-model-9999",
                execution_mode=ExecutionMode.LIVE_PROVIDER,
            )
        )
    assert real_key not in str(bad_model_exc.value)

    # 2. Invalid API key returns ProviderAuthError (HTTP 400/401/403) without leaking the key
    fake_bad_key = "AIza" + "SyInvalidKeyForLiveAuthFailureTest000"
    monkeypatch.setenv("GEMINI_API_KEY", fake_bad_key)
    with pytest.raises(ProviderAuthError) as bad_key_exc:
        adapter.invoke(
            ModelRequest(
                workspace_id="ws_live_err",
                task_id=None,
                role_id="market_researcher",
                operation="research.gather",
                payload={"stored_evidence": []},
                provider="gemini",
                model=DEFAULT_GEMINI_ROLE_MODELS["market_researcher"],
                execution_mode=ExecutionMode.LIVE_PROVIDER,
            )
        )
    assert fake_bad_key not in str(bad_key_exc.value)
