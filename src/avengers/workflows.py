"""Controlled end-to-end research workflow runner (explicitly tagged synthetic/local baseline)."""

from __future__ import annotations

from typing import Any

from avengers.app import AvengersPlatform
from avengers.models import Actor, ActorType, WorkspaceMode

CONTROLLED_MARVEL_SOURCES: list[dict[str, Any]] = [
    {
        "source_ref": "fixture://marvel-official-slate-summary",
        "origin_group": "marvel_official_fixture",
        "canon_class": "official_announcement",
        "rights_status": "verified_public",
        "excerpt": (
            "[SYNTHETIC FIXTURE] Marvel Studios confirmed theatrical release structure "
            "separating mainline Avengers tentpoles from standalone character arcs."
        ),
        "limitations": [
            "Synthetic offline fixture; live studio press verification not connected in MVP."
        ],
    },
    {
        "source_ref": "fixture://trade-boxoffice-industry-summary",
        "origin_group": "entertainment_trade_fixture",
        "canon_class": "official_announcement",
        "rights_status": "verified_public",
        "excerpt": (
            "[SYNTHETIC FIXTURE] Trade coverage highlights audience interest in clear "
            "canon timelines distinguishing MCU films from comics history."
        ),
        "limitations": [
            "Synthetic offline fixture; no live search volume or analytics API connected."
        ],
    },
    {
        "source_ref": "fixture://community-fan-speculation",
        "origin_group": "fan_community_fixture",
        "canon_class": "rumour",
        "rights_status": "verified_public",
        "excerpt": (
            "[SYNTHETIC FIXTURE] Unconfirmed social posts speculate on surprise character "
            "cameos without studio confirmation."
        ),
        "limitations": ["Unverified rumour; must never be reported as official MCU canon."],
    },
]


def run_controlled_marvel_workflow(
    platform: AvengersPlatform,
    owner: Actor,
    *,
    workspace_slug: str = "marvel-venture-controlled",
) -> dict[str, Any]:
    """Execute one complete, human-approved, $0.00 Marvel research workflow end-to-end."""
    ws = platform.control_plane.create_workspace(
        actor=owner,
        slug=workspace_slug,
        name="Marvel Content & Discovery Venture (Controlled Baseline)",
        domain_profile="marvel_media",
        workspace_mode=WorkspaceMode.CONTROLLED,
    )
    budget_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="budget.allocate",
        tier=1,
        scope={"credits": 500},
        rationale="Controlled MVP baseline virtual credit pool (non-monetary)",
    )
    platform.vledger.allocate_budget(
        actor=owner,
        workspace_id=ws.id,
        scope_type="workspace",
        scope_id=ws.id,
        limit_credits=500,
        period="goal",
        approval_id=budget_appr.id,
        idempotency_key=f"alloc:{ws.id}:baseline",
    )

    goal = platform.orchestrator.create_goal(
        actor=owner,
        workspace_id=ws.id,
        title="Marvel Canon & Audience Topic Research Baseline",
        objective=(
            "Gather provenance-tagged Marvel evidence separating official announcements "
            "from rumours, synthesize content opportunities, and independently fact-check."
        ),
        approved_budget_credits=300,
        idempotency_key=f"goal:{ws.id}:baseline",
    )

    orch = Actor(
        actor_type=ActorType.ORCHESTRATOR, actor_id="agent:orchestrator", role_id="orchestrator"
    )
    t1 = platform.orchestrator.propose_task(
        actor=orch,
        workspace_id=ws.id,
        goal_id=goal["id"],
        task_type="research.gather",
        title="Collect provenance-tagged Marvel sources",
        owner_role_id="market_researcher",
        reviewer_role_id="fact_checker",
        bounty_credits=100,
        inputs={"topic": "MCU canon vs rumour editorial opportunities"},
        acceptance_criteria=["All claims cite stored evidence_id", "Canon classes valid"],
        idempotency_key=f"task:{goal['id']}:t1",
    )
    t2 = platform.orchestrator.propose_task(
        actor=orch,
        workspace_id=ws.id,
        goal_id=goal["id"],
        task_type="analysis.synthesize",
        title="Synthesize Marvel topic opportunity matrix",
        owner_role_id="specialist_analyst",
        reviewer_role_id="fact_checker",
        bounty_credits=100,
        inputs={"research_task_id": t1["id"]},
        acceptance_criteria=["Every finding cites >=1 stored evidence_id"],
        idempotency_key=f"task:{goal['id']}:t2",
        depends_on=[t1["id"]],
    )
    t3 = platform.orchestrator.propose_task(
        actor=orch,
        workspace_id=ws.id,
        goal_id=goal["id"],
        task_type="audit.fact_check",
        title="Independent fact-check of AnalysisMatrix",
        owner_role_id="fact_checker",
        reviewer_role_id="orchestrator",
        bounty_credits=100,
        inputs={"target_task_id": t2["id"]},
        acceptance_criteria=["Verify hashes, citations, rights, and canon tags"],
        idempotency_key=f"task:{goal['id']}:t3",
        depends_on=[t2["id"]],
    )

    plan_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="plan.approve",
        tier=1,
        scope={"goal_id": goal["id"], "task_ids": [t1["id"], t2["id"], t3["id"]]},
        rationale="Approve bounded 3-task research plan",
    )
    accept_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="task.accept_final",
        tier=1,
        scope={"goal_id": goal["id"]},
        rationale="Owner acceptance authorization for verified research outputs",
    )

    for tid in (t1["id"], t2["id"], t3["id"]):
        platform.orchestrator.approve_task(
            actor=owner, workspace_id=ws.id, task_id=tid, approval_id=plan_appr.id
        )

    # Execute T1 (Market Researcher)
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t1["id"])
    t1_done = platform.runtime.run_market_researcher(
        workspace_id=ws.id,
        task_id=t1["id"],
        source_inputs=CONTROLLED_MARVEL_SOURCES,
        idempotency_key=f"submit:{t1['id']}:v1",
        is_synthetic=True,
    )
    platform.vledger.charge_operating_cost(
        actor=owner,
        workspace_id=ws.id,
        task_id=t1["id"],
        credits=10,
        idempotency_key=f"opcost:{t1['id']}",
        memo="Simulated local research effort charge",
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t1["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t1["id"], approval_id=accept_appr.id
    )

    # Execute T2 (Specialist Analyst)
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t2["id"])
    ev_ids = list(t1_done["output"]["evidence_ids"])
    platform.runtime.run_specialist_analyst(
        workspace_id=ws.id,
        task_id=t2["id"],
        evidence_ids=ev_ids,
        idempotency_key=f"submit:{t2['id']}:v1",
        is_synthetic=True,
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t2["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t2["id"], approval_id=accept_appr.id
    )

    # Execute T3 (Fact Checker)
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t3["id"])
    t3_done = platform.runtime.run_fact_checker(
        workspace_id=ws.id,
        audit_task_id=t3["id"],
        target_task_id=t2["id"],
        idempotency_key=f"submit:{t3['id']}:v1",
        is_synthetic=True,
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t3["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t3["id"], approval_id=accept_appr.id
    )

    # Baseline scorecards (sample_size=1 -> intentionally NOT eligible for budget shift)
    platform.evaluation.score_role(
        actor=owner,
        workspace_id=ws.id,
        role_id="market_researcher",
        task_id=t1["id"],
        dimension_scores={
            "evidence_completeness": 95,
            "first_pass_acceptance": 100,
            "honest_limitations": 100,
            "policy_safety": 100,
            "delivery_reliability": 100,
        },
        sample_size=1,
        notes="Controlled synthetic baseline run",
    )
    platform.evaluation.score_role(
        actor=owner,
        workspace_id=ws.id,
        role_id="specialist_analyst",
        task_id=t2["id"],
        dimension_scores={
            "citation_grounding": 100,
            "reviewer_value": 90,
            "uncertainty_calibration": 95,
            "policy_safety": 100,
            "delivery_reliability": 100,
        },
        sample_size=1,
        notes="Controlled synthetic baseline run",
    )
    platform.evaluation.score_role(
        actor=owner,
        workspace_id=ws.id,
        role_id="fact_checker",
        task_id=t3["id"],
        dimension_scores={
            "defect_detection_accuracy": 100,
            "false_positive_discipline": 100,
            "independence": 100,
            "safety_escalation_responsiveness": 100,
            "timeliness": 100,
        },
        sample_size=1,
        notes="Controlled synthetic baseline run",
    )

    chain = platform.audit.verify_chain()
    return {
        "workspace_id": ws.id,
        "goal_id": goal["id"],
        "task_ids": {"research": t1["id"], "analysis": t2["id"], "fact_check": t3["id"]},
        "fact_check_verdict": t3_done["output"]["verdict"],
        "virtual_balances": platform.vledger.get_workspace_balances(ws.id),
        "virtual_trial_balance": platform.vledger.trial_balance(ws.id),
        "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(ws.id),
        "audit_chain_valid": chain.valid,
        "audit_event_count": chain.event_count,
        "is_synthetic_baseline": True,
    }


LIVE_PUBLIC_MARVEL_SOURCES: list[dict[str, Any]] = [
    {
        "source_ref": "https://www.marvel.com/movies",
        "origin_group": "marvel_official_catalog",
        "canon_class": "released_mcu",
        "rights_status": "verified_public",
        "excerpt": (
            "Marvel Studios organizes the Marvel Cinematic Universe into numbered Phases "
            "grouped into multi-year Sagas (such as the Infinity Saga and Multiverse Saga), "
            "linking solo character films with ensemble Avengers tentpole releases."
        ),
        "limitations": [
            "Bounded to provided approved source excerpt; no live web crawler connected."
        ],
    },
    {
        "source_ref": "https://www.marvel.com/comics",
        "origin_group": "marvel_comics_editorial",
        "canon_class": "comics_canon",
        "rights_status": "verified_public",
        "excerpt": (
            "Marvel Comics storylines (Earth-616 continuity) frequently inspire MCU film "
            "adaptations while remaining a distinct continuity from theatrical MCU canon."
        ),
        "limitations": [
            "Comics continuity differs from theatrical MCU canon and must be labeled separately."
        ],
    },
    {
        "source_ref": "community://unconfirmed-phase-rumour-note",
        "origin_group": "fan_speculation_forum",
        "canon_class": "rumour",
        "rights_status": "verified_public",
        "excerpt": (
            "Unverified online fan posts speculate about unannounced surprise cameos and "
            "unconfirmed release date shifts without official Marvel Studios confirmation."
        ),
        "limitations": [
            "Single-origin unconfirmed rumour; must never be presented as official MCU canon."
        ],
    },
]


def run_gemini_workforce_workflow(
    platform: AvengersPlatform,
    owner: Actor,
    *,
    workspace_slug: str = "marvel-gemini-live",
    title: str = "Marvel Canon vs. Rumour Audience Guide",
    objective: str = (
        "Decompose goal, gather provenance-tagged Marvel evidence separating MCU/comics canon "
        "from unconfirmed rumours, synthesize editorial opportunities, and fact-check."
    ),
    domain_profile: str = "marvel_media",
    sources: list[dict[str, Any]] | None = None,
    workspace_mode: WorkspaceMode = WorkspaceMode.LIVE,
) -> dict[str, Any]:
    """Execute all 4 MVP agents end-to-end using real Google Gemini API calls ($0.00 Free Tier)."""
    approved_sources = list(sources) if sources else list(LIVE_PUBLIC_MARVEL_SOURCES)
    ws = platform.control_plane.create_workspace(
        actor=owner,
        slug=workspace_slug,
        name="Marvel Content Desk (Gemini Exclusive)",
        domain_profile=domain_profile,
        workspace_mode=workspace_mode,
    )
    budget_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="budget.allocate",
        tier=1,
        scope={"credits": 500},
        rationale="Non-monetary virtual credit pool for 4-agent Gemini workflow",
    )
    platform.vledger.allocate_budget(
        actor=owner,
        workspace_id=ws.id,
        scope_type="workspace",
        scope_id=ws.id,
        limit_credits=500,
        period="goal",
        approval_id=budget_appr.id,
        idempotency_key=f"alloc:{ws.id}:gemini",
    )
    goal = platform.orchestrator.create_goal(
        actor=owner,
        workspace_id=ws.id,
        title=title,
        objective=objective,
        approved_budget_credits=300,
        idempotency_key=f"goal:{ws.id}:gemini",
    )

    # Agent 1: Manager / Orchestrator via Google Gemini
    plan_result = platform.runtime.run_orchestrator_plan(
        workspace_id=ws.id,
        goal_id=goal["id"],
        title=title,
        objective=objective,
        approved_budget_credits=300,
        sources=approved_sources,
        idempotency_prefix=f"gemini-task:{goal['id']}",
        execution_backend="gemini",
        is_synthetic=False,
    )
    t1, t2, t3 = plan_result["tasks"]

    plan_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="plan.approve",
        tier=1,
        scope={"goal_id": goal["id"], "task_ids": [t1["id"], t2["id"], t3["id"]]},
        rationale="Owner approves Gemini Orchestrator bounded 3-task plan",
    )
    accept_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="task.accept_final",
        tier=1,
        scope={"goal_id": goal["id"]},
        rationale="Owner final acceptance authorization for verified Gemini outputs",
    )
    for tid in (t1["id"], t2["id"], t3["id"]):
        platform.orchestrator.approve_task(
            actor=owner, workspace_id=ws.id, task_id=tid, approval_id=plan_appr.id
        )

    orch = Actor(
        actor_type=ActorType.ORCHESTRATOR, actor_id="agent:orchestrator", role_id="orchestrator"
    )

    # Agent 2: Market Researcher via Google Gemini
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t1["id"])
    t1_done = platform.runtime.run_market_researcher(
        workspace_id=ws.id,
        task_id=t1["id"],
        source_inputs=approved_sources,
        idempotency_key=f"gemini-submit:{t1['id']}:v1",
        is_synthetic=False,
        execution_backend="gemini",
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t1["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t1["id"], approval_id=accept_appr.id
    )

    # Agent 3: Specialist Analyst via Google Gemini
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t2["id"])
    ev_ids = list(t1_done["output"]["evidence_ids"])
    t2_done = platform.runtime.run_specialist_analyst(
        workspace_id=ws.id,
        task_id=t2["id"],
        evidence_ids=ev_ids,
        idempotency_key=f"gemini-submit:{t2['id']}:v1",
        is_synthetic=False,
        execution_backend="gemini",
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t2["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t2["id"], approval_id=accept_appr.id
    )

    # Agent 4: Fact Checker via Google Gemini
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t3["id"])
    t3_done = platform.runtime.run_fact_checker(
        workspace_id=ws.id,
        audit_task_id=t3["id"],
        target_task_id=t2["id"],
        idempotency_key=f"gemini-submit:{t3['id']}:v1",
        is_synthetic=False,
        execution_backend="gemini",
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t3["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t3["id"], approval_id=accept_appr.id
    )

    chain = platform.audit.verify_chain()
    return {
        "workspace_id": ws.id,
        "goal_id": goal["id"],
        "provider": "gemini",
        "billing_tier": platform.gemini_config.billing_tier,
        "task_ids": {"research": t1["id"], "analysis": t2["id"], "fact_check": t3["id"]},
        "agent_runs": {
            "orchestrator": plan_result["model_telemetry"],
            "market_researcher": t1_done["output"]["_model_telemetry"],
            "specialist_analyst": t2_done["output"]["_model_telemetry"],
            "fact_checker": t3_done["output"]["_model_telemetry"],
        },
        "fact_check_verdict": t3_done["output"]["verdict"],
        "token_usage": platform.actual_costs.token_usage_summary(ws.id),
        "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(ws.id),
        "virtual_balances": platform.vledger.get_workspace_balances(ws.id),
        "virtual_trial_balance": platform.vledger.trial_balance(ws.id),
        "audit_chain_valid": chain.valid,
        "audit_event_count": chain.event_count,
        "is_synthetic_baseline": False,
    }
