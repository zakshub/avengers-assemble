"""Tests for Issue #23: collaboration splits, bidding, non-consensus competition, & providers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from avengers.app import AvengersPlatform
from avengers.errors import (
    PolicyDeniedError,
    ProviderAuthError,
    SpendViolationError,
    ValidationError,
)
from avengers.gateway.providers import (
    AnthropicProviderAdapter,
    GeminiProviderAdapter,
    OpenAIProviderAdapter,
    OpenRouterFreeAdapter,
    TokenPriceMicrosPerMillion,
)
from avengers.gateway.router import ModelRequest, RoutePolicy
from avengers.models import Actor, ActorType, ExecutionMode, RightsStatus


def test_collaboration_bounty_split_conserves_exact_integer_credits(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "collab.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(actor=owner, slug="collab-ws", name="Collab")
        appr_b = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=ws.id,
            action_class="budget.allocate",
            tier=1,
            scope={},
            rationale="ok",
        )
        platform.vledger.allocate_budget(
            actor=owner,
            workspace_id=ws.id,
            scope_type="workspace",
            scope_id=ws.id,
            limit_credits=200,
            period="fixed",
            approval_id=appr_b.id,
            idempotency_key="alloc-collab",
        )
        goal = platform.orchestrator.create_goal(
            actor=owner,
            workspace_id=ws.id,
            title="Collab Goal",
            objective="Split reward cleanly",
            approved_budget_credits=100,
            idempotency_key="goal-collab",
        )
        orch = Actor(ActorType.ORCHESTRATOR, "agent:orchestrator", "orchestrator")
        task = platform.orchestrator.propose_task(
            actor=orch,
            workspace_id=ws.id,
            goal_id=goal["id"],
            task_type="analysis.synthesize",
            title="Joint analysis",
            owner_role_id="specialist_analyst",
            reviewer_role_id="fact_checker",
            bounty_credits=100,
            inputs={},
            acceptance_criteria=["cited"],
            idempotency_key="t-collab",
        )
        appr_p = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=ws.id,
            action_class="plan.approve",
            tier=1,
            scope={},
            rationale="ok",
        )
        platform.orchestrator.approve_task(
            actor=owner, workspace_id=ws.id, task_id=task["id"], approval_id=appr_p.id
        )

        # Single-agent share rejected for collaboration split
        with pytest.raises(ValidationError, match="at least 2"):
            platform.vledger.release_collaboration_bounty(
                actor=owner,
                workspace_id=ws.id,
                task_id=task["id"],
                shares={"specialist_analyst": 100},
                approval_id=appr_p.id,
                idempotency_key="bad-split",
            )

        platform.vledger.release_collaboration_bounty(
            actor=owner,
            workspace_id=ws.id,
            task_id=task["id"],
            shares={"market_researcher": 40, "specialist_analyst": 45, "fact_checker": 15},
            approval_id=appr_p.id,
            idempotency_key="collab-split-1",
        )
        assert platform.vledger.get_balance(ws.id, "task_escrow") == 0
        assert platform.vledger.get_balance(ws.id, "agent:market_researcher") == 40
        assert platform.vledger.get_balance(ws.id, "agent:specialist_analyst") == 45
        assert platform.vledger.get_balance(ws.id, "agent:fact_checker") == 15
        assert platform.vledger.trial_balance(ws.id) == 0
    finally:
        platform.close()


def test_competitive_bidding_and_non_consensus_evidence_judging(tmp_path: Path) -> None:
    """Prove 2 agreeing uncited candidates STILL lose to 1 evidence-cited candidate."""
    platform = AvengersPlatform(tmp_path / "comp.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(
            actor=owner, slug="comp-ws", name="Comp WS", domain_profile="marvel_media"
        )
        goal = platform.orchestrator.create_goal(
            actor=owner,
            workspace_id=ws.id,
            title="Competition Goal",
            objective="Test bidding and evidence-first judging",
            approved_budget_credits=100,
            idempotency_key="goal-comp",
        )
        orch = Actor(ActorType.ORCHESTRATOR, "agent:orchestrator", "orchestrator")
        res_agent = Actor(ActorType.AGENT, "agent:market_researcher", "market_researcher")
        ana_agent = Actor(ActorType.AGENT, "agent:specialist_analyst", "specialist_analyst")
        fc_agent = Actor(ActorType.AGENT, "agent:fact_checker", "fact_checker")

        t1 = platform.orchestrator.propose_task(
            actor=orch,
            workspace_id=ws.id,
            goal_id=goal["id"],
            task_type="analysis.synthesize",
            title="Compare Marvel canon hypotheses",
            owner_role_id="specialist_analyst",
            reviewer_role_id="fact_checker",
            bounty_credits=100,
            inputs={},
            acceptance_criteria=["evidence-cited"],
            idempotency_key="t-comp",
        )

        # Ineligible role cannot bid on analysis.synthesize
        with pytest.raises(PolicyDeniedError):
            platform.market.submit_bid(
                actor=res_agent,
                workspace_id=ws.id,
                task_id=t1["id"],
                proposed_credits=80,
                estimated_seconds=60,
                expected_quality_notes="Wrong role",
            )

        # Bid exceeding task bounty ceiling rejected
        with pytest.raises(ValidationError, match="exceed task bounty"):
            platform.market.submit_bid(
                actor=ana_agent,
                workspace_id=ws.id,
                task_id=t1["id"],
                proposed_credits=150,
                estimated_seconds=60,
                expected_quality_notes="Overpriced",
            )

        bid1 = platform.market.submit_bid(
            actor=ana_agent,
            workspace_id=ws.id,
            task_id=t1["id"],
            proposed_credits=90,
            estimated_seconds=120,
            expected_quality_notes="Deep citation matrix",
        )
        bid2 = platform.market.submit_bid(
            actor=ana_agent,
            workspace_id=ws.id,
            task_id=t1["id"],
            proposed_credits=75,
            estimated_seconds=90,
            expected_quality_notes="Lean cited matrix",
        )
        selected = platform.market.select_bid(
            actor=orch,
            workspace_id=ws.id,
            task_id=t1["id"],
            bid_id=bid2["id"],
            rationale="Lower virtual cost with faster turnaround",
        )
        assert selected["status"] == "selected"
        assert platform.market.get_bid(ws.id, bid1["id"])["status"] == "rejected"

        # Record 1 real stored evidence item
        ev = platform.evidence.record_evidence(
            actor=res_agent,
            workspace_id=ws.id,
            source_ref="fixture://official-press",
            origin_group="marvel_official",
            canon_class="official_announcement",
            rights_status=RightsStatus.VERIFIED_PUBLIC,
            excerpt="Official slate confirmation.",
            limitations=[],
            is_synthetic=True,
        )

        # 2 candidates form a FALSE CONSENSUS with fabricated/empty citations;
        # 1 minority candidate cites stored evidence -> minority MUST win!
        comp = platform.market.evaluate_competition(
            judge_actor=fc_agent,
            workspace_id=ws.id,
            task_id=t1["id"],
            candidates=[
                {
                    "candidate_id": "cand_consensus_1",
                    "provider": "openai",
                    "model": "gpt-sim",
                    "output": {"findings": [{"statement": "Popular rumour", "evidence_ids": []}]},
                },
                {
                    "candidate_id": "cand_consensus_2",
                    "provider": "anthropic",
                    "model": "claude-sim",
                    "output": {
                        "findings": [{"statement": "Popular rumour", "evidence_ids": ["ev_fake"]}]
                    },
                },
                {
                    "candidate_id": "cand_verified_minority",
                    "provider": "gemini",
                    "model": "gemini-sim",
                    "output": {
                        "findings": [
                            {"statement": "Official slate confirmed", "evidence_ids": [ev["id"]]}
                        ]
                    },
                },
            ],
        )
        assert comp["consensus_not_proof_verified"] is True
        assert comp["winner_candidate_id"] == "cand_verified_minority"
    finally:
        platform.close()


def test_http_provider_adapters_fail_closed_and_compute_exact_micro_costs(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Verify HTTP provider adapters fail closed without keys and compute exact micro-USD."""
    for env_key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(env_key, raising=False)

    platform = AvengersPlatform(tmp_path / "providers.sqlite3", exclusive_live_provider=None)
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(actor=owner, slug="prov-ws", name="Providers")

        req_base = dict(
            workspace_id=ws.id,
            task_id=None,
            role_id="specialist_analyst",
            operation="analysis.synthesize",
            payload={"topic": "test"},
            execution_mode=ExecutionMode.LIVE_PROVIDER,
        )

        # Missing API keys fail closed (never silently mock!)
        with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
            OpenAIProviderAdapter().invoke(
                ModelRequest(provider="openai", model="gpt-4o-mini", **req_base)
            )
        with pytest.raises(ValidationError, match="ANTHROPIC_API_KEY"):
            AnthropicProviderAdapter().invoke(
                ModelRequest(provider="anthropic", model="claude-3-5-haiku", **req_base)
            )
        with pytest.raises(ProviderAuthError, match="GEMINI_API_KEY"):
            GeminiProviderAdapter().invoke(
                ModelRequest(provider="gemini", model="gemini-4-hydrogen", **req_base)
            )
        with pytest.raises(SpendViolationError, match=":free"):
            OpenRouterFreeAdapter().invoke(
                ModelRequest(provider="openrouter_free", model="openai/gpt-4o", **req_base)
            )

        # Offline transport test verifying exact micro-USD calculation & gateway integration
        monkeypatch.setenv("OPENAI_API_KEY", "test-unit-only-key")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-unit-only-key")
        monkeypatch.setenv("GEMINI_API_KEY", "test-unit-only-key")
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-unit-only-key")

        def fake_openai(
            url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
        ) -> dict[str, Any]:
            assert "Bearer " in headers["Authorization"]
            return {
                "choices": [{"message": {"content": json.dumps({"answer": "from_gpt"})}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            }

        def fake_anthropic(
            url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
        ) -> dict[str, Any]:
            assert "x-api-key" in headers
            return {
                "content": [{"text": json.dumps({"answer": "from_claude"})}],
                "usage": {"input_tokens": 1000, "output_tokens": 500},
            }

        def fake_gemini(
            url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
        ) -> dict[str, Any]:
            assert "x-goog-api-key" in headers
            return {
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"answer": "from_gem"})}]}}
                ],
                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 500},
            }

        def fake_openrouter_free(
            url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
        ) -> dict[str, Any]:
            return {
                "choices": [{"message": {"content": json.dumps({"answer": "from_free_router"})}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 200, "cost": 0},
            }

        price = TokenPriceMicrosPerMillion(
            input_micros_per_m=1_000_000, output_micros_per_m=2_000_000
        )
        # 1000 in @ $1/1M = 1000 micros; 500 out @ $2/1M = 1000 micros -> 2000 micros total
        assert price.compute_cost_micros(1000, 500) == 2000

        platform.gateway.register_adapter(
            OpenAIProviderAdapter(pricing_by_model={"gpt-test": price}, http_transport=fake_openai)
        )
        platform.gateway.register_adapter(
            AnthropicProviderAdapter(
                pricing_by_model={"claude-test": price}, http_transport=fake_anthropic
            )
        )
        platform.gateway.register_adapter(
            GeminiProviderAdapter(
                pricing_by_model={"gemini-test": price}, http_transport=fake_gemini
            )
        )
        platform.gateway.register_adapter(
            OpenRouterFreeAdapter(http_transport=fake_openrouter_free)
        )

        platform.gateway.allow_route(
            RoutePolicy("openrouter_free", "meta/llama:free", ExecutionMode.LIVE_PROVIDER, 0, True)
        )
        r_free = platform.gateway.dispatch(
            actor=owner,
            request=ModelRequest(provider="openrouter_free", model="meta/llama:free", **req_base),
        )
        assert r_free.output["answer"] == "from_free_router"
        assert r_free.actual_cost_micros == 0

        # Paid route requires explicit Tier 2 approval; succeeds within cap and records exact micros
        paid_appr = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=ws.id,
            action_class="model.live_paid_call",
            tier=2,
            scope={"max_cost_micros": 10_000},
            rationale="Offline unit test of exact cost accounting",
        )
        for prov, mod in (
            ("openai", "gpt-test"),
            ("anthropic", "claude-test"),
            ("gemini", "gemini-test"),
        ):
            platform.gateway.allow_route(
                RoutePolicy(prov, mod, ExecutionMode.LIVE_PROVIDER, 2_000, True)
            )
            resp = platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    provider=prov, model=mod, approval_id=paid_appr.id, **req_base
                ),
            )
            assert resp.actual_cost_micros == 2_000

        assert platform.actual_costs.total_actual_cost_micros(ws.id) == 6_000
    finally:
        platform.close()
