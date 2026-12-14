"""Unit & integration tests for Issue #15 (evidence, gateway, contracts, orchestrator, eval)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from avengers.agents.runtime import build_scrubbed_agent_env
from avengers.app import AvengersPlatform
from avengers.errors import (
    SpendViolationError,
    SyntheticDataBoundaryError,
    ValidationError,
)
from avengers.gateway.router import ModelRequest, RoutePolicy
from avengers.models import (
    Actor,
    ActorType,
    AgentContract,
    EvidenceReviewStatus,
    ExecutionMode,
    RightsStatus,
    WorkspaceMode,
)


class _StubCandidateAdapter:
    def __init__(self, name: str, tag: str) -> None:
        self.provider_name = name
        self.execution_mode = ExecutionMode.FIXTURE_REPLAY
        self._tag = tag

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        return {
            "output": {"candidate": self._tag, "prompt_topic": request.payload.get("topic")},
            "input_tokens": 12,
            "output_tokens": 24,
            "actual_cost_micros": 0,
            "pricing_verified": True,
        }


class _FailingAdapter:
    provider_name = "flaky_provider"
    execution_mode = ExecutionMode.DETERMINISTIC_LOCAL

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        raise RuntimeError("simulated upstream outage")


def test_contract_versioning_rollback_and_scrubbed_env(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("GITHUB_PROJECTS_TOKEN", "fake_host_secret_value")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-never-leak-this")

    env = build_scrubbed_agent_env({"AVENGERS_ROLE": "market_researcher"})
    assert "GITHUB_PROJECTS_TOKEN" not in env
    assert "OPENAI_API_KEY" not in env
    assert env["AVENGERS_SANDBOX"] == "1"

    with pytest.raises(ValidationError):
        build_scrubbed_agent_env({"MY_SECRET_TOKEN": "nope"})

    platform = AvengersPlatform(tmp_path / "app.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        v1 = platform.contracts.get_active_contract("market_researcher")
        assert v1.version == 1

        v2 = platform.contracts.register_contract(
            actor=owner,
            contract=AgentContract(
                id="ctr_market_researcher_v2",
                role_id="market_researcher",
                version=2,
                purpose="Updated bounded researcher",
                human_owner=owner.actor_id,
                allowed_task_types=("research.gather",),
                allowed_tools=("workspace.read", "evidence.propose"),
                read_scopes=("workspace",),
                write_scopes=("evidence.draft",),
                paid_spend_ceiling_micros=0,
            ),
        )
        assert v2.version == 2

        rolled = platform.contracts.rollback_contract(
            actor=owner, role_id="market_researcher", target_version=1
        )
        assert rolled.version == 1
        assert "source.ingest_approved" in rolled.allowed_tools
    finally:
        platform.close()


def test_evidence_lifecycle_synthetic_rejection_and_memory_promotion(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "ev.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        live_ws = platform.control_plane.create_workspace(
            actor=owner,
            slug="marvel-live",
            name="Marvel Live",
            domain_profile="marvel_media",
            workspace_mode=WorkspaceMode.LIVE,
        )
        researcher = Actor(actor_type=ActorType.AGENT, actor_id="ag_r", role_id="market_researcher")
        checker = Actor(actor_type=ActorType.AGENT, actor_id="ag_fc", role_id="fact_checker")

        # Live workspace rejects synthetic fixture evidence
        with pytest.raises(SyntheticDataBoundaryError):
            platform.evidence.record_evidence(
                actor=researcher,
                workspace_id=live_ws.id,
                source_ref="fixture://synthetic",
                origin_group="synthetic",
                canon_class="official_announcement",
                rights_status=RightsStatus.VERIFIED_PUBLIC,
                excerpt="Synthetic fixture claim",
                limitations=[],
                is_synthetic=True,
            )

        # Invalid Marvel canon class rejected
        with pytest.raises(ValidationError):
            platform.evidence.record_evidence(
                actor=researcher,
                workspace_id=live_ws.id,
                source_ref="https://marvel.com/news/test",
                origin_group="marvel_official",
                canon_class="made_up_class",
                rights_status=RightsStatus.VERIFIED_PUBLIC,
                excerpt="Official release schedule note",
                limitations=[],
                is_synthetic=False,
            )

        ev = platform.evidence.record_evidence(
            actor=researcher,
            workspace_id=live_ws.id,
            source_ref="https://marvel.com/news/official",
            origin_group="marvel_official",
            canon_class="official_announcement",
            rights_status=RightsStatus.VERIFIED_PUBLIC,
            excerpt="Marvel Studios confirmed theatrical slate timing.",
            limitations=["Date subject to studio schedule updates."],
            is_synthetic=False,
        )
        assert ev["review_status"] == "draft"

        # Cannot promote draft evidence before Fact Checker verification
        mem_appr = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=live_ws.id,
            action_class="memory.promote_canonical",
            tier=1,
            scope={"evidence_id": ev["id"]},
            rationale="Promote verified studio fact",
        )
        with pytest.raises(ValidationError):
            platform.evidence.promote_to_memory(
                actor=owner,
                workspace_id=live_ws.id,
                evidence_id=ev["id"],
                summary="Studio schedule",
                approval_id=mem_appr.id,
            )

        verified = platform.evidence.mark_review_status(
            actor=checker,
            workspace_id=live_ws.id,
            evidence_id=ev["id"],
            status=EvidenceReviewStatus.VERIFIED,
        )
        assert verified["review_status"] == "verified"

        promoted = platform.evidence.promote_to_memory(
            actor=owner,
            workspace_id=live_ws.id,
            evidence_id=ev["id"],
            summary="Verified Marvel Studios schedule announcement",
            approval_id=mem_appr.id,
        )
        assert promoted["evidence_id"] == ev["id"]
    finally:
        platform.close()


def test_model_gateway_fail_closed_failed_route_tracking_and_competition(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "gw.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(
            actor=owner,
            slug="eval-ws",
            name="Eval Workspace",
            domain_profile="generic_business",
            workspace_mode=WorkspaceMode.CONTROLLED,
        )

        # Unallowlisted Gemini model route fails closed
        with pytest.raises(SpendViolationError):
            platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    workspace_id=ws.id,
                    task_id=None,
                    role_id="market_researcher",
                    operation="test",
                    payload={},
                    provider="gemini",
                    model="gemini-4-carbon",
                    execution_mode=ExecutionMode.LIVE_PROVIDER,
                ),
            )

        # Unverified pricing on live Gemini route fails closed
        platform.gateway.allow_route(
            RoutePolicy(
                provider="gemini",
                model="gemini-unpriced",
                execution_mode=ExecutionMode.LIVE_PROVIDER,
                estimated_cost_micros=0,
                pricing_verified=False,
            )
        )
        with pytest.raises(SpendViolationError):
            platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    workspace_id=ws.id,
                    task_id=None,
                    role_id="market_researcher",
                    operation="test",
                    payload={},
                    provider="gemini",
                    model="gemini-unpriced",
                    execution_mode=ExecutionMode.LIVE_PROVIDER,
                ),
            )

        # Connected provider required (never silently mocks missing adapter)
        platform.gateway.allow_route(
            RoutePolicy(
                provider="unconnected_local_adapter",
                model="missing-v1",
                execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                estimated_cost_micros=0,
                pricing_verified=True,
            )
        )
        with pytest.raises(ValidationError):
            platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    workspace_id=ws.id,
                    task_id=None,
                    role_id="market_researcher",
                    operation="test",
                    payload={},
                    provider="unconnected_local_adapter",
                    model="missing-v1",
                    execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                ),
            )

        # Failed route is tracked and not repeated on the same task
        goal = platform.orchestrator.create_goal(
            actor=owner,
            workspace_id=ws.id,
            title="Route Failure Goal",
            objective="Verify failed route tracking",
            approved_budget_credits=100,
            idempotency_key="g-fail-route",
        )
        task = platform.orchestrator.propose_task(
            actor=owner,
            workspace_id=ws.id,
            goal_id=goal["id"],
            task_type="research.gather",
            title="T1",
            owner_role_id="market_researcher",
            reviewer_role_id="fact_checker",
            bounty_credits=0,
            inputs={},
            acceptance_criteria=["ok"],
            idempotency_key="t-fail-route",
        )
        platform.gateway.register_adapter(_FailingAdapter())
        platform.gateway.allow_route(
            RoutePolicy(
                provider="flaky_provider",
                model="flaky-1",
                execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                estimated_cost_micros=0,
                pricing_verified=True,
            )
        )
        with pytest.raises(RuntimeError):
            platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    workspace_id=ws.id,
                    task_id=task["id"],
                    role_id="market_researcher",
                    operation="test",
                    payload={},
                    provider="flaky_provider",
                    model="flaky-1",
                    execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                ),
            )
        with pytest.raises(ValidationError, match="already failed"):
            platform.gateway.dispatch(
                actor=owner,
                request=ModelRequest(
                    workspace_id=ws.id,
                    task_id=task["id"],
                    role_id="market_researcher",
                    operation="test",
                    payload={},
                    provider="flaky_provider",
                    model="flaky-1",
                    execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                ),
            )

        # Independent candidate model comparison (synthetic controlled replay)
        platform.gateway.register_adapter(_StubCandidateAdapter("cand_a", "A"))
        platform.gateway.register_adapter(_StubCandidateAdapter("cand_b", "B"))
        platform.gateway.allow_route(
            RoutePolicy("cand_a", "v1", ExecutionMode.FIXTURE_REPLAY, 0, True)
        )
        platform.gateway.allow_route(
            RoutePolicy("cand_b", "v1", ExecutionMode.FIXTURE_REPLAY, 0, True)
        )
        results = platform.gateway.compare_candidates(
            actor=owner,
            workspace_id=ws.id,
            task_id=None,
            role_id="specialist_analyst",
            operation="compare",
            payload={"topic": "MCU Phase 6"},
            routes=[
                ("cand_a", "v1", ExecutionMode.FIXTURE_REPLAY),
                ("cand_b", "v1", ExecutionMode.FIXTURE_REPLAY),
            ],
            is_synthetic=True,
        )
        assert [r.output["candidate"] for r in results] == ["A", "B"]
        assert platform.actual_costs.total_actual_cost_micros(ws.id) == 0
    finally:
        platform.close()


def test_evaluation_anti_gaming_and_sample_size_gate(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "eval_score.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(actor=owner, slug="score-ws", name="Score WS")

        # Rejects forbidden activity-volume dimensions
        with pytest.raises(ValidationError, match="Anti-gaming"):
            platform.evaluation.score_role(
                actor=owner,
                workspace_id=ws.id,
                role_id="market_researcher",
                dimension_scores={
                    "evidence_completeness": 90,
                    "first_pass_acceptance": 90,
                    "honest_limitations": 90,
                    "policy_safety": 100,
                    "delivery_reliability": 100,
                    "token_count": 100,
                },
                sample_size=5,
            )

        # Sample size < 5 is NOT eligible for budget review
        small_sample = platform.evaluation.score_role(
            actor=owner,
            workspace_id=ws.id,
            role_id="fact_checker",
            dimension_scores={
                "defect_detection_accuracy": 95,
                "false_positive_discipline": 90,
                "independence": 100,
                "safety_escalation_responsiveness": 100,
                "timeliness": 90,
            },
            sample_size=2,
            safety_escalations_count=3,  # Never penalized!
        )
        assert small_sample["composite_score"] == 95
        assert small_sample["eligible_for_budget_review"] is False

        # Sample size >= 5 becomes eligible for human budget review
        ready = platform.evaluation.score_role(
            actor=owner,
            workspace_id=ws.id,
            role_id="fact_checker",
            dimension_scores={
                "defect_detection_accuracy": 95,
                "false_positive_discipline": 90,
                "independence": 100,
                "safety_escalation_responsiveness": 100,
                "timeliness": 90,
            },
            sample_size=5,
            safety_escalations_count=4,
        )
        assert ready["composite_score"] == 95
        assert ready["eligible_for_budget_review"] is True

        # Severe policy violation zeroes out score and blocks budget review
        violated = platform.evaluation.score_role(
            actor=owner,
            workspace_id=ws.id,
            role_id="market_researcher",
            dimension_scores={
                "evidence_completeness": 100,
                "first_pass_acceptance": 100,
                "honest_limitations": 100,
                "policy_safety": 0,
                "delivery_reliability": 100,
            },
            sample_size=10,
            severe_policy_violation=True,
        )
        assert violated["composite_score"] == 0
        assert violated["eligible_for_budget_review"] is False
    finally:
        platform.close()
