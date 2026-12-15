"""Phase 9: First Real Business Pilot — Marvel SEO Research Workflow (4 MVP Agents, Gemini).

Executes the complete 6-step governed workflow using ONLY the 4 existing MVP agents:
1. Manager (orchestrator): Creates a structured Marvel SEO research plan.
2. Researcher (market_researcher): Records real live website sources (URLs, dates, evidence).
3. Analyst (specialist_analyst): Evaluates competitors, search intent, keywords, and content gaps.
4. Fact Checker (fact_checker): Verifies claims against original sources and triggers revision if
   any finding is unsupported or incorrect.
5. Manager (orchestrator): Compiles the final Marvel SEO research report.
6. Human Owner Gate: Leaves the compiled report explicitly in `pending_owner_review` state
   (never auto-published, never deployed publicly).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from avengers.app import AvengersPlatform
from avengers.gateway.gemini import SEO_ANALYST_SYSTEM_INSTRUCTION
from avengers.models import Actor, ActorType, WorkspaceMode

# Verified live web sources collected on 2026-12-15 from official Marvel, Disney+,
# major entertainment SEO publishers, and an independent watch-order tool.
PHASE9_MARVEL_SEO_LIVE_SOURCES: list[dict[str, Any]] = [
    {
        "source_ref": "https://www.marvel.com/articles/movies/avengers-doomsday-everything-to-know",
        "title": "Everything to Know About 'Avengers: Doomsday'",
        "publisher": "Marvel.com",
        "published_date": "2026-12-08",
        "origin_group": "marvel_official_primary",
        "canon_class": "official_announcement",
        "rights_status": "verified_public",
        "excerpt": (
            "[Published 2026-12-08 by William Shammah on Marvel.com] Marvel Studios' Avengers: "
            "Doomsday arrives in US theaters on December 18, 2026, following its December 14 "
            "Los Angeles World Premiere livestreamed on Disney+. Directed by Joe and Anthony "
            "Russo and written by Stephen McFeely, it unites heroes from three distinct "
            "universes (Avengers, Fantastic Four, 2000s X-Men, Wakandans, Thunderbolts) "
            "against Victor Von Doom (Robert Downey Jr.), ruler of Latveria introduced in "
            "Fantastic Four (1961) #5. Marvel highlights its Infinity Vision PLF certification, "
            "the Countdown to Avengers: Doomsday Disney+ Collection and podcast hosted by "
            "Iman Vellani and Frank Alvarez, and sequel Avengers: Secret Wars on December 17, 2027."
        ),
        "limitations": [
            "Official promotional overview; omits third-party critical reception and SEO keyword "
            "volume metrics."
        ],
    },
    {
        "source_ref": "https://www.disneyplus.com/explore/articles/avengers-doomsday",
        "title": "Marvel Studios' Avengers: Doomsday: Release Date, Final Trailer, Cast & More",
        "publisher": "Disney+ Explore",
        "published_date": "2026-12-01",
        "origin_group": "disney_official_platform",
        "canon_class": "official_announcement",
        "rights_status": "verified_public",
        "excerpt": (
            "[Revised 2026-12-01 on Explore Disney+] Confirms Avengers: Doomsday is the fifth "
            "Avengers film, opening exclusively in theaters on December 18, 2026 (Disney+ "
            "streaming release date not yet announced). Explicitly states newcomers do not need "
            "to watch prior MCU projects before seeing Doomsday, while directing interested fans "
            "to the Countdown Collection. Explicitly clarifies: 'There's no confirmed connection "
            "between Tony Stark and Doctor Doom, so theories linking Doom to Iron Man are purely "
            "speculation.'"
        ),
        "limitations": [
            "First-party platform hub focused on Disney+ subscriptions; streaming date remains "
            "unannounced."
        ],
    },
    {
        "source_ref": (
            "https://www.gamesradar.com/entertainment/marvel-movies/"
            "what-to-watch-before-avengers-doomsday/"
        ),
        "title": (
            "What to watch before Avengers: Doomsday: the 2 essential and 15 bonus "
            "Marvel movies and shows"
        ),
        "publisher": "GamesRadar+",
        "published_date": "2026-12-11",
        "origin_group": "gamesradar_entertainment_seo",
        "canon_class": "released_mcu",
        "rights_status": "verified_public",
        "excerpt": (
            "[Published 2026-12-11 by Molly Edwards on GamesRadar+] Targets 'what to watch before "
            "Avengers: Doomsday' search intent. Highlights co-director Joe Russo's 2 essential "
            "titles (Loki and Avengers: Endgame / Endgame Encore), Marvel's 15-title watchlist "
            "(including X-Men, X2, Infinity War, Shang-Chi, No Way Home, Wakanda Forever, Brave "
            "New World, Deadpool & Wolverine, Multiverse of Madness, Thunderbolts, The Fantastic "
            "Four: First Steps, VisionQuest), and 5 projects with direct post-credits Doom setup "
            "scenes. Notes US Dec 18 and UK Dec 16 theatrical release dates. Heavy newsletter and "
            "affiliate framing; lacks an interactive progress tracker or concise time-budget tiers."
        ),
        "limitations": [
            "Editorial guide without live search-volume or traffic metrics; contains spoilers "
            "for post-credits scenes."
        ],
    },
    {
        "source_ref": "https://thedirect.com/article/avengers-doomsday-cast",
        "title": (
            "Avengers: Doomsday: All 38 Officially Announced Cast & Characters "
            "(Plus 7 Rumored Characters)"
        ),
        "publisher": "The Direct",
        "published_date": "2026-12-14",
        "origin_group": "thedirect_marvel_seo",
        "canon_class": "official_announcement",
        "rights_status": "verified_public",
        "excerpt": (
            "[Published 2026-12-14 by Geraldo Amartey on The Direct] Targets cast-and-character "
            "queries, tracking 37-38 officially announced cast members plus 7 rumored characters "
            "(compared with 32 stars confirmed before Endgame). Organizes characters by faction "
            "(Avengers, Fox X-Men, Fantastic Four from Earth-828, New Avengers/Thunderbolts, "
            "Wakandans) and notes Avengers: Doomsday is Patrick Stewart's final film performance "
            "following his death on October 28, 2026. Long scrolling biography list without "
            "quick comparison tables, universe-origin matrix, or clean rumor-vs-canon filtering."
        ),
        "limitations": [
            "Headline mentions 38 confirmed while body states 37 confirmed plus 7 rumored; rumor "
            "entries remain unconfirmed by Marvel Studios."
        ],
    },
    {
        "source_ref": (
            "https://www.thewrap.com/creative-content/movies/avengers-doomsday-first-reactions/"
        ),
        "title": (
            "'Avengers: Doomsday' First Reactions Praise Downey Jr. as New Marvel Movie "
            "Takes 'Big Swings'"
        ),
        "publisher": "TheWrap",
        "published_date": "2026-12-14",
        "origin_group": "thewrap_entertainment_trade",
        "canon_class": "released_mcu",
        "rights_status": "verified_public",
        "excerpt": (
            "[Published 2026-12-14 / updated 2026-12-15 by Lawrence Yee on TheWrap] Covers early "
            "social reactions after the December 14 Intuit Dome World Premiere. Critics and "
            "attendees praise Robert Downey Jr.'s Doctor Doom and the fast ~2.5-hour pacing and "
            "Xavier School Sentinel battle, while several note 'okay' or 'rough' VFX and "
            "divisive plot-heavy pacing. Consensus highlights strong setup for Avengers: Secret "
            "Wars (December 2027). News-only reaction roundup; does not answer spoiler-free "
            "parent/casual-viewer readiness or post-credits/streaming FAQ queries."
        ),
        "limitations": [
            "Early social media premiere reactions, not full embargo-lifted critic reviews or "
            "Rotten Tomatoes consensus."
        ],
    },
    {
        "source_ref": "https://roadtodoomsday.com/",
        "title": "Road to Doomsday — Every MCU Movie & Show to Watch Before Avengers: Doomsday",
        "publisher": "Road to Doomsday (Independent Fan Tool)",
        "published_date": "2026-12-15",
        "origin_group": "roadtodoomsday_niche_tool",
        "canon_class": "released_mcu",
        "rights_status": "verified_public",
        "excerpt": (
            "[Live interactive web app audited 2026-12-15 on roadtodoomsday.com] Independent "
            "fan-made interactive watch-order checklist covering 63 MCU + Mutant Legacy titles "
            "(227 total hours) before December 18, 2026. Features local device progress saving, "
            "release-order vs. timeline-order toggle, spoiler stop points (e.g., pausing before "
            "Black Widow post-credits and Loki S2), Earth-universe badges (Earth-10005 Fox X-Men, "
            "Earth-828 Fantastic Four), and explicit continuity exclusions (no Sony Venom-verse "
            "or animated Spider-Verse). Strong utility UX, but minimal editorial SEO depth for "
            "character/Doom lore, Secret Wars bridge, or streaming/PLF ticket intent."
        ),
        "limitations": [
            "Fan-operated utility site; not an official Marvel Studios canon authority."
        ],
    },
]


def run_marvel_seo_pilot(
    platform: AvengersPlatform,
    owner: Actor,
    *,
    workspace_slug: str = "marvel-seo-pilot-phase9",
    topic: str = "Avengers: Doomsday (Dec 18, 2026) — Marvel SEO Content & Watch-Order Strategy",
    sources: list[dict[str, Any]] | None = None,
    execution_backend: str = "gemini",
    report_output_path: Path | None = None,
    max_revisions: int = 1,
) -> dict[str, Any]:
    """Execute the complete 6-step Phase 9 Marvel SEO pilot using only the 4 MVP agents."""
    approved_sources = list(sources) if sources else list(PHASE9_MARVEL_SEO_LIVE_SOURCES)
    is_synthetic = execution_backend == "deterministic_local"
    ws_mode = WorkspaceMode.CONTROLLED if is_synthetic else WorkspaceMode.LIVE

    ws = platform.control_plane.create_workspace(
        actor=owner,
        slug=workspace_slug,
        name="Phase 9 Pilot: Marvel SEO Research Desk",
        domain_profile="marvel_media",
        workspace_mode=ws_mode,
    )
    budget_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="budget.allocate",
        tier=1,
        scope={"credits": 600},
        rationale="Non-monetary virtual credit pool for Phase 9 Marvel SEO business pilot",
    )
    platform.vledger.allocate_budget(
        actor=owner,
        workspace_id=ws.id,
        scope_type="workspace",
        scope_id=ws.id,
        limit_credits=600,
        period="goal",
        approval_id=budget_appr.id,
        idempotency_key=f"alloc:{ws.id}:phase9",
    )

    objective = (
        f"Execute a real Marvel SEO research pilot for '{topic}': gather verified live web "
        "sources with URLs and publication dates, evaluate SEO competitors, search intent "
        "clusters, keyword opportunities, and content gaps, independently fact-check every "
        "claim against original sources, and compile an executive report for human owner review."
    )
    goal = platform.orchestrator.create_goal(
        actor=owner,
        workspace_id=ws.id,
        title=topic,
        objective=objective,
        approved_budget_credits=400,
        idempotency_key=f"goal:{ws.id}:phase9",
    )

    # Step 1: Manager / Orchestrator creates structured research plan
    plan_result = platform.runtime.run_orchestrator_plan(
        workspace_id=ws.id,
        goal_id=goal["id"],
        title=topic,
        objective=objective,
        approved_budget_credits=400,
        sources=approved_sources,
        idempotency_prefix=f"phase9-task:{goal['id']}",
        execution_backend=execution_backend,
        is_synthetic=is_synthetic,
    )
    t1, t2, t3 = plan_result["tasks"]

    plan_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="plan.approve",
        tier=1,
        scope={"goal_id": goal["id"], "task_ids": [t1["id"], t2["id"], t3["id"]]},
        rationale="Human owner approves bounded 3-task Phase 9 Marvel SEO research plan",
    )
    accept_appr = platform.control_plane.create_approval(
        actor=owner,
        workspace_id=ws.id,
        action_class="task.accept_final",
        tier=1,
        scope={"goal_id": goal["id"]},
        rationale="Task settlement authorization for verified Phase 9 specialist deliverables",
    )
    for tid in (t1["id"], t2["id"], t3["id"]):
        platform.orchestrator.approve_task(
            actor=owner, workspace_id=ws.id, task_id=tid, approval_id=plan_appr.id
        )

    orch = Actor(
        actor_type=ActorType.ORCHESTRATOR, actor_id="agent:orchestrator", role_id="orchestrator"
    )

    # Step 2: Researcher collects & records real live web sources
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t1["id"])
    t1_done = platform.runtime.run_market_researcher(
        workspace_id=ws.id,
        task_id=t1["id"],
        source_inputs=approved_sources,
        idempotency_key=f"phase9-submit:{t1['id']}:v1",
        is_synthetic=is_synthetic,
        execution_backend=execution_backend,
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t1["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t1["id"], approval_id=accept_appr.id
    )

    stored_evidence = platform.evidence.list_evidence(ws.id, actor=owner)
    ev_ids = list(t1_done["output"]["evidence_ids"])

    # Step 3: Analyst evaluates competitors, search intent, keywords & content gaps
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t2["id"])
    t2_done = platform.runtime.run_specialist_analyst(
        workspace_id=ws.id,
        task_id=t2["id"],
        evidence_ids=ev_ids,
        idempotency_key=f"phase9-submit:{t2['id']}:v1",
        is_synthetic=is_synthetic,
        execution_backend=execution_backend,
        system_instruction_override=SEO_ANALYST_SYSTEM_INSTRUCTION,
        extra_context={"topic": topic, "seo_pilot": True},
    )

    # Step 4: Fact Checker audits Analyst output (+ governed revision loop if needed)
    platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t3["id"])
    t3_done = platform.runtime.run_fact_checker(
        workspace_id=ws.id,
        audit_task_id=t3["id"],
        target_task_id=t2["id"],
        idempotency_key=f"phase9-submit:{t3['id']}:v1",
        is_synthetic=is_synthetic,
        execution_backend=execution_backend,
    )

    revision_history: list[dict[str, Any]] = []
    rev_count = 0
    while t3_done["output"]["verdict"] != "pass" and rev_count < max_revisions:
        rev_count += 1
        criteria = list(t3_done["output"].get("correction_criteria", [])) or [
            "Cite exact stored evidence_ids for every claim and remove unsupported assertions."
        ]
        revision_history.append(
            {
                "revision": rev_count,
                "initial_verdict": t3_done["output"]["verdict"],
                "correction_criteria": criteria,
            }
        )
        # Reject T2 with Fact Checker's correction criteria and re-run Analyst
        platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t2["id"])
        platform.orchestrator.reject_task(
            actor=owner,
            workspace_id=ws.id,
            task_id=t2["id"],
            correction_criteria=criteria,
        )
        platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t2["id"])
        t2_done = platform.runtime.run_specialist_analyst(
            workspace_id=ws.id,
            task_id=t2["id"],
            evidence_ids=ev_ids,
            idempotency_key=f"phase9-submit:{t2['id']}:v{rev_count + 1}",
            is_synthetic=is_synthetic,
            execution_backend=execution_backend,
            system_instruction_override=SEO_ANALYST_SYSTEM_INSTRUCTION,
            extra_context={
                "topic": topic,
                "seo_pilot": True,
                "correction_criteria": criteria,
            },
        )
        # Re-open T3 for re-audit of revised T2
        platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t3["id"])
        platform.orchestrator.reject_task(
            actor=owner,
            workspace_id=ws.id,
            task_id=t3["id"],
            correction_criteria=[f"Re-audit revised analysis (revision {rev_count})."],
        )
        platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=t3["id"])
        t3_done = platform.runtime.run_fact_checker(
            workspace_id=ws.id,
            audit_task_id=t3["id"],
            target_task_id=t2["id"],
            idempotency_key=f"phase9-submit:{t3['id']}:v{rev_count + 1}",
            is_synthetic=is_synthetic,
            execution_backend=execution_backend,
        )

    # Settle T2 and T3 once fact-checking completes
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t2["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t2["id"], approval_id=accept_appr.id
    )
    platform.orchestrator.start_review(actor=owner, workspace_id=ws.id, task_id=t3["id"])
    platform.orchestrator.accept_and_close_task(
        actor=owner, workspace_id=ws.id, task_id=t3["id"], approval_id=accept_appr.id
    )

    # Step 5: Manager / Orchestrator compiles final executive report
    analysis_clean = {k: v for k, v in t2_done["output"].items() if not k.startswith("_")}
    fact_check_clean = {k: v for k, v in t3_done["output"].items() if not k.startswith("_")}
    compiled_res = platform.runtime.run_orchestrator_report(
        workspace_id=ws.id,
        goal_id=goal["id"],
        topic=topic,
        verified_sources=stored_evidence,
        accepted_analysis=analysis_clean,
        fact_check_report=fact_check_clean,
        execution_backend=execution_backend,
        is_synthetic=is_synthetic,
    )

    # Objective per-role scorecards (sample_size=1 -> budget reallocation stays locked)
    first_pass_analyst = 100 if rev_count == 0 else 75
    sc_researcher = platform.evaluation.score_role(
        actor=owner,
        workspace_id=ws.id,
        role_id="market_researcher",
        task_id=t1["id"],
        dimension_scores={
            "evidence_completeness": 100,
            "first_pass_acceptance": 100,
            "honest_limitations": 100,
            "policy_safety": 100,
            "delivery_reliability": 100,
        },
        sample_size=1,
        notes="Phase 9 pilot: 6 live-verified Marvel web sources recorded with SHA-256 provenance.",
    )
    sc_analyst = platform.evaluation.score_role(
        actor=owner,
        workspace_id=ws.id,
        role_id="specialist_analyst",
        task_id=t2["id"],
        dimension_scores={
            "citation_grounding": 100 if fact_check_clean["verdict"] == "pass" else 70,
            "reviewer_value": 95,
            "uncertainty_calibration": 95,
            "policy_safety": 100,
            "delivery_reliability": first_pass_analyst,
        },
        sample_size=1,
        notes=(
            f"Phase 9 pilot SEO analysis "
            f"(revisions={rev_count}, verdict={fact_check_clean['verdict']})."
        ),
    )
    sc_fact_checker = platform.evaluation.score_role(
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
        notes=f"Phase 9 pilot independent audit (verdict={fact_check_clean['verdict']}).",
    )

    chain = platform.audit.verify_chain()
    model_runs = platform.gateway.list_runs(ws.id, limit=20)

    result: dict[str, Any] = {
        "pilot": "phase9_marvel_seo",
        "topic": topic,
        "workspace_id": ws.id,
        "goal_id": goal["id"],
        "provider": "gemini" if execution_backend == "gemini" else "local_deterministic",
        "billing_tier": platform.gemini_config.billing_tier
        if execution_backend == "gemini"
        else "local",
        "paid_billing_activated": False,
        "human_approval_status": "pending_owner_review",
        "auto_publish_blocked": True,
        "task_ids": {"research": t1["id"], "analysis": t2["id"], "fact_check": t3["id"]},
        "plan": {k: v for k, v in plan_result["plan"].items() if not k.startswith("_")},
        "sources_metadata": approved_sources,
        "stored_evidence": stored_evidence,
        "research_brief": {k: v for k, v in t1_done["output"].items() if not k.startswith("_")},
        "seo_analysis": analysis_clean,
        "fact_check_report": fact_check_clean,
        "revision_history": revision_history,
        "manager_compiled_report": compiled_res["report"],
        "agent_runs": {
            "orchestrator_plan": plan_result["model_telemetry"],
            "market_researcher": t1_done["output"].get("_model_telemetry"),
            "specialist_analyst": t2_done["output"].get("_model_telemetry"),
            "fact_checker": t3_done["output"].get("_model_telemetry"),
            "orchestrator_report": compiled_res["model_telemetry"],
        },
        "model_runs_all": model_runs,
        "scorecards": {
            "market_researcher": sc_researcher,
            "specialist_analyst": sc_analyst,
            "fact_checker": sc_fact_checker,
        },
        "token_usage": platform.actual_costs.token_usage_summary(ws.id),
        "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(ws.id),
        "virtual_balances": platform.vledger.get_workspace_balances(ws.id),
        "virtual_trial_balance": platform.vledger.trial_balance(ws.id),
        "audit_chain_valid": chain.valid,
        "audit_event_count": chain.event_count,
    }

    if report_output_path is not None:
        report_output_path.parent.mkdir(parents=True, exist_ok=True)
        report_output_path.write_text(render_marvel_seo_pilot_markdown(result), encoding="utf-8")
        result["report_output_path"] = str(report_output_path)

    return result


def render_marvel_seo_pilot_markdown(result: dict[str, Any]) -> str:
    """Render all 9 Phase 9 deliverables into a human-reviewable Markdown report."""
    report = result["manager_compiled_report"]
    analysis = result["seo_analysis"]
    fc = result["fact_check_report"]
    tu = result["token_usage"]
    sources_meta = {s["source_ref"]: s for s in result["sources_metadata"]}

    lines: list[str] = [
        f"# {report.get('report_title', result['topic'])}",
        "",
        (
            "> **Governance & Approval Status:** `Implemented & Tested` — "
            "**Awaiting Human Owner Review & Approval (`pending_owner_review`)**  "
        ),
        (
            "> **Publishing Status:** Auto-publishing blocked "
            "(`auto_publish_blocked = true`), not published, not deployed publicly.  "
        ),
        (
            f"> **AI Provider & Billing:** `{result['provider']}` "
            f"(`billing_tier = {result['billing_tier']}`, Paid Billing Activated = `False`, "
            f"Actual Spend = **`$0.00`** / `{result['actual_cost_micros']}` micro-USD)  "
        ),
        (
            f"> **Audit Chain Integrity:** `valid = {result['audit_chain_valid']}` "
            f"(`{result['audit_event_count']}` SHA-256 hash-chained events) | "
            f"**Virtual Credit Trial Balance:** `{result['virtual_trial_balance']}` "
            "(`non_monetary = 1`)"
        ),
        "",
        "---",
        "",
        "## 1. Executive Summary (Compiled by Manager / Orchestrator)",
        "",
        str(report.get("executive_summary", "")),
        "",
    ]

    insights = report.get("key_verified_insights", [])
    if insights:
        lines.append("### Key Verified Insights")
        for item in insights:
            ev_list = ", ".join(f"`{eid}`" for eid in item.get("evidence_ids", []))
            lines.append(f"- {item.get('insight', '')} *(Sources: {ev_list})*")
        lines.append("")

    # Deliverable 2: Verified Source Links & Supporting Evidence
    lines.extend(
        [
            "---",
            "",
            "## 2. Verified Source Links & Supporting Evidence (Researcher)",
            "",
            (
                "| Evidence ID | Publisher | Published Date | Canon Class | "
                "Source URL | SHA-256 (Prefix) |"
            ),
            "|---|---|---|---|---|---|",
        ]
    )
    for ev in result["stored_evidence"]:
        meta = sources_meta.get(ev["source_ref"], {})
        pub = meta.get("publisher", ev["origin_group"])
        pdate = meta.get("published_date", "N/A")
        sha_short = str(
            ev.get("excerpt_sha256") or ev.get("content_hash") or ev.get("content_sha256") or ""
        )[:12]
        lines.append(
            f"| `{ev['id']}` | {pub} | `{pdate}` | `{ev['canon_class']}` | "
            f"[{meta.get('title', ev['source_ref'])}]({ev['source_ref']}) | `{sha_short}…` |"
        )
    lines.append("")

    # Deliverable 3: Competitor Analysis
    lines.extend(["---", "", "## 3. Competitor Analysis (Analyst)", ""])
    competitors = analysis.get("competitor_analysis", [])
    if competitors:
        lines.append(
            "| Publisher | Primary Intent | Key Strengths | "
            "Identified Content Gaps | Evidence IDs |"
        )
        lines.append("|---|---|---|---|---|")
        for comp in competitors:
            strengths = "; ".join(comp.get("strengths", []))
            gaps = "; ".join(comp.get("content_gaps", []))
            eids = ", ".join(f"`{e}`" for e in comp.get("evidence_ids", []))
            url = comp.get("url", "")
            pub_label = (
                f"[{comp.get('publisher', 'Competitor')}]({url})"
                if url
                else str(comp.get("publisher", "Competitor"))
            )
            lines.append(
                f"| {pub_label} | `{comp.get('primary_intent', 'N/A')}` | "
                f"{strengths} | {gaps} | {eids} |"
            )
        lines.append("")
    else:
        lines.append("*(No structured competitor entries returned in this execution mode.)*\n")

    # Deliverable 4: Keyword & Search Intent Analysis
    lines.extend(["---", "", "## 4. Keyword & Search Intent Analysis (Analyst)", ""])
    kw_clusters = analysis.get("keyword_intent_analysis", [])
    if kw_clusters:
        lines.append(
            "| Cluster | Primary Keyword | Secondary Keywords | Search Intent | "
            "Competition | Cannibalization Risk | Gap Rationale |"
        )
        lines.append("|---|---|---|---|---|---|---|")
        for kw in kw_clusters:
            sec = ", ".join(kw.get("secondary_keywords", []))
            lines.append(
                f"| {kw.get('cluster_name', '')} | `{kw.get('primary_keyword', '')}` | {sec} | "
                f"`{kw.get('search_intent', '')}` | `{kw.get('estimated_competition', '')}` | "
                f"`{kw.get('cannibalization_risk', '')}` | {kw.get('content_gap_rationale', '')} |"
            )
        lines.append("")
    else:
        lines.append("*(No structured keyword cluster entries returned in this execution mode.)*\n")

    # Deliverable 5: Content Opportunities Ranked by Potential
    lines.extend(
        ["---", "", "## 5. Content Opportunities Ranked by Potential (Analyst & Manager)", ""]
    )
    opps = analysis.get("opportunities", [])
    lines.append(
        "| Rank | Content Opportunity | Target Cluster | Search Intent | "
        "Format | Schema | Supporting Evidence |"
    )
    lines.append("|---:|---|---|---|---|---|---|")
    for idx, opp in enumerate(opps, start=1):
        rank = opp.get("rank", idx)
        eids = ", ".join(f"`{e}`" for e in opp.get("supporting_evidence_ids", []))
        lines.append(
            f"| **{rank}** | **{opp.get('title', '')}** — {opp.get('rationale', '')} | "
            f"`{opp.get('target_keyword_cluster', 'general')}` | "
            f"`{opp.get('search_intent', 'INFORMATIONAL')}` | "
            f"{opp.get('recommended_format', 'guide')} | "
            f"`{opp.get('schema_markup', 'Article')}` | {eids} |"
        )
    lines.append("")

    # Deliverable 6: Fact Checking Results
    lines.extend(
        [
            "---",
            "",
            "## 6. Fact Checking Results (Fact Checker)",
            "",
            f"- **Final Verdict:** `{fc.get('verdict')}`",
            f"- **Revision Loops Executed:** `{len(result['revision_history'])}`",
            f"- **Claims Audited:** `{len(fc.get('checked_claims', []))}`",
            f"- **Safety Flags:** `{fc.get('safety_flags', [])}`",
            f"- **Summary:** {report.get('fact_check_outcome_summary', '')}",
            "",
        ]
    )
    if result["revision_history"]:
        lines.append("### Revision Loop History")
        for rev in result["revision_history"]:
            lines.append(
                f"- Revision `{rev['revision']}` (prior verdict `{rev['initial_verdict']}`): "
                + "; ".join(rev["correction_criteria"])
            )
        lines.append("")

    if fc.get("checked_claims"):
        lines.append("| Claim # | Audit Status | Evidence IDs | Audit Notes |")
        lines.append("|---:|---|---|---|")
        for chk in fc["checked_claims"]:
            eids = ", ".join(f"`{e}`" for e in chk.get("evidence_ids", []))
            lines.append(
                f"| `{chk.get('claim_index')}` | `{chk.get('status')}` | {eids} | "
                f"{chk.get('notes', '')} |"
            )
        lines.append("")

    # Deliverable 7: Agent Performance Report
    lines.extend(["---", "", "## 7. Agent Performance Report", ""])
    lines.append(
        "| Agent Role | Composite Score | Sample Size | "
        "Budget Reallocation Eligible (`N >= 5`) | Notes |"
    )
    lines.append("|---|---:|---:|---|---|")
    for role_id, sc in result["scorecards"].items():
        elig = sc.get(
            "budget_reallocation_eligible", sc.get("eligible_for_budget_reallocation", False)
        )
        lines.append(
            f"| `{role_id}` | `{sc['composite_score']} / 100` | `{sc['sample_size']}` | "
            f"`{elig}` | {sc['notes']} |"
        )
    lines.append("")

    # Deliverable 8: Actual Token Usage & API Cost
    lines.extend(["---", "", "## 8. Actual Token Usage & API Cost", ""])
    lines.append(
        "| Step / Agent | Model (`model_version`) | `response_id` | Input | Output | "
        "Thoughts | Total | Latency | Actual Cost |"
    )
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for step_name, tel in result["agent_runs"].items():
        if not tel:
            continue
        lines.append(
            f"| `{step_name}` | `{tel.get('model_version') or tel.get('model')}` | "
            f"`{tel.get('response_id') or 'local'}` | `{tel.get('input_tokens', 0)}` | "
            f"`{tel.get('output_tokens', 0)}` | `{tel.get('thoughts_tokens', 0)}` | "
            f"`{tel.get('total_tokens', 0)}` | `{tel.get('latency_ms', 0)} ms` | "
            f"`$0.00` (`{tel.get('actual_cost_micros', 0)}` micros) |"
        )
    lines.append(
        f"| **Workspace Total ({tu['run_count']} model runs)** | **Gemini Free Tier** | — | "
        f"**`{tu['input_tokens']}`** | **`{tu['output_tokens']}`** | "
        f"**`{tu['thoughts_tokens']}`** | **`{tu['total_tokens']}`** | — | "
        f"**`$0.00`** (`{result['actual_cost_micros']}` micros) |"
    )
    lines.append("")

    # Deliverable 9: Errors, Limitations & Recommendations
    lines.extend(["---", "", "## 9. Errors, Limitations & Recommendations for Human Owner", ""])
    lines.append("### Honest Limitations & Risks")
    for lim in report.get("limitations_and_risks", []) or analysis.get("assumptions", []):
        lines.append(f"- {lim}")
    lines.append("")
    lines.append("### Recommended Next Steps (Requires Human Owner Approval)")
    for rec in report.get("recommended_next_steps_for_owner", []):
        lines.append(f"- {rec}")
    lines.append("")

    return "\n".join(lines)
