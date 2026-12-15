"""Offline tests for Phase 9 Marvel SEO Business Pilot workflow, revision loop, and report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from avengers.app import AvengersPlatform
from avengers.gateway.providers import GeminiProviderAdapter
from avengers.pilot import (
    PHASE9_MARVEL_SEO_LIVE_SOURCES,
    render_marvel_seo_pilot_markdown,
    run_marvel_seo_pilot,
)


def test_phase9_marvel_seo_pilot_full_workflow_revision_loop_and_report(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Verify all 6 steps, Fact Checker revision loop, $0.00 cost, and human review gate."""
    fake_key = "AIza" + "SyPhase9PilotOfflineTestKey123456"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    analyst_calls = {"count": 0}
    seen_ops: list[str] = []

    def transport(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        assert url.startswith("https://generativelanguage.googleapis.com/v1beta/models/")
        assert fake_key not in url
        envelope = json.loads(body["contents"][0]["parts"][0]["text"])
        op = envelope["operation"]
        payload = envelope["payload"]
        seen_ops.append(op)

        if op == "plan.decompose":
            out: dict[str, Any] = {
                "goal_id": payload["goal_id"],
                "plan_rationale": "Bounded 3-task Marvel SEO pilot plan.",
                "total_bounty_credits": 300,
                "tasks": [
                    {
                        "task_type": "research.gather",
                        "title": "Collect verified live Avengers: Doomsday web sources",
                        "owner_role_id": "market_researcher",
                        "reviewer_role_id": "fact_checker",
                        "bounty_credits": 100,
                        "acceptance_criteria": ["Cite exact stored evidence_ids"],
                    },
                    {
                        "task_type": "analysis.synthesize",
                        "title": "Evaluate SEO competitors, search intent, and content gaps",
                        "owner_role_id": "specialist_analyst",
                        "reviewer_role_id": "fact_checker",
                        "bounty_credits": 120,
                        "acceptance_criteria": ["Rank content opportunities with evidence_ids"],
                    },
                    {
                        "task_type": "audit.fact_check",
                        "title": "Audit SEO findings against original live sources",
                        "owner_role_id": "fact_checker",
                        "reviewer_role_id": "orchestrator",
                        "bounty_credits": 80,
                        "acceptance_criteria": ["Return unsupported findings for correction"],
                    },
                ],
            }
        elif op == "research.gather":
            evs = payload["stored_evidence"]
            out = {
                "summary": f"Recorded {len(evs)} verified live Marvel sources.",
                "evidence_ids": [e["id"] for e in evs],
                "claims": [
                    {
                        "statement": e["excerpt"][:120],
                        "evidence_ids": [e["id"]],
                        "canon_class": e["canon_class"],
                        "origin_group": e["origin_group"],
                    }
                    for e in evs
                ],
                "unknowns": ["No paid keyword search volume API connected."],
            }
        elif op == "analysis.synthesize":
            analyst_calls["count"] += 1
            evs = payload["stored_evidence"]
            ev0 = evs[0]["id"]
            ev1 = evs[2]["id"]
            if analyst_calls["count"] == 1:
                # First pass intentionally omits an evidence_id so Fact Checker triggers revision
                out = {
                    "findings": [
                        {
                            "statement": "Unsupported claim missing evidence citation.",
                            "evidence_ids": [],
                            "origin_groups": ["unknown"],
                            "confidence": "low_single_origin",
                            "limitations": ["Needs citation"],
                        }
                    ],
                    "competitor_analysis": [],
                    "keyword_intent_analysis": [],
                    "opportunities": [],
                    "assumptions": ["No paid keyword volume API connected."],
                }
            else:
                assert payload.get("correction_criteria")
                out = {
                    "findings": [
                        {
                            "statement": (
                                "Avengers: Doomsday opens Dec 18, 2026 and creates immediate "
                                "watch-order and Doctor Doom lore search demand."
                            ),
                            "evidence_ids": [ev0, ev1],
                            "origin_groups": [evs[0]["origin_group"], evs[2]["origin_group"]],
                            "confidence": "high",
                            "limitations": ["Qualitative demand only; no paid volume API."],
                        }
                    ],
                    "competitor_analysis": [
                        {
                            "publisher": "GamesRadar+",
                            "url": evs[2]["source_ref"],
                            "primary_intent": "INFORMATIONAL",
                            "strengths": ["Fast editorial coverage of Joe Russo's 2 essentials"],
                            "content_gaps": ["No interactive checklist or time-budget tiers"],
                            "evidence_ids": [ev1],
                        }
                    ],
                    "keyword_intent_analysis": [
                        {
                            "cluster_name": "Doomsday Watch Order",
                            "primary_keyword": "what to watch before avengers doomsday",
                            "secondary_keywords": ["avengers doomsday essential movies"],
                            "search_intent": "INFORMATIONAL",
                            "estimated_competition": "high",
                            "cannibalization_risk": "medium",
                            "content_gap_rationale": "Static lists lack spoiler-free tiers.",
                            "supporting_evidence_ids": [ev1],
                        }
                    ],
                    "opportunities": [
                        {
                            "rank": 1,
                            "title": "Spoiler-Free Avengers: Doomsday Watch-Order Hub",
                            "target_keyword_cluster": "Doomsday Watch Order",
                            "search_intent": "INFORMATIONAL",
                            "recommended_format": "pillar guide",
                            "schema_markup": "FAQPage",
                            "rationale": "Serves casual viewers before Dec 18 release.",
                            "supporting_evidence_ids": [ev0, ev1],
                            "risks": ["High publisher competition"],
                        }
                    ],
                    "assumptions": ["No paid keyword volume API connected."],
                }
        elif op == "audit.fact_check":
            pre = payload["pre_audit_checks"]
            out = {
                "target_task_id": payload["target_task_id"],
                "verdict": pre["verdict"],
                "checked_claims": pre["checked_claims"],
                "correction_criteria": pre["correction_criteria"],
                "safety_flags": pre["safety_flags"],
            }
        elif op == "report.compile":
            out = {
                "report_title": "Phase 9 Marvel SEO Pilot Report — Avengers: Doomsday",
                "topic": payload["topic"],
                "executive_summary": "Verified 4-agent Marvel SEO pilot report ready for review.",
                "key_verified_insights": [
                    {
                        "insight": "Watch-order and Doctor Doom lore show clear editorial gaps.",
                        "evidence_ids": [payload["verified_sources"][0]["id"]],
                    }
                ],
                "competitor_takeaways": ["GamesRadar+ lacks spoiler-free time-budget tiers."],
                "top_seo_priorities": [
                    {
                        "rank": 1,
                        "title": "Spoiler-Free Avengers: Doomsday Watch-Order Hub",
                        "why_now": "Theatrical launch on Dec 18, 2026.",
                        "target_intent": "INFORMATIONAL",
                    }
                ],
                "fact_check_outcome_summary": "Revision loop caught uncited claim; final pass.",
                "limitations_and_risks": ["No paid keyword volume API connected."],
                "recommended_next_steps_for_owner": ["Approve report before drafting any content."],
                "human_approval_required": True,
                "auto_publish_blocked": True,
            }
        else:
            raise AssertionError(f"Unexpected op: {op}")

        return {
            "responseId": f"resp_phase9_{op}_{len(seen_ops)}",
            "modelVersion": "gemini-4-hydrogen",
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(out)}]}}
            ],
            "usageMetadata": {
                "promptTokenCount": 120,
                "candidatesTokenCount": 80,
                "thoughtsTokenCount": 20,
                "totalTokenCount": 220,
            },
        }

    platform = AvengersPlatform(tmp_path / "phase9_pilot.sqlite3")
    platform.gateway.register_adapter(GeminiProviderAdapter(http_transport=transport))
    try:
        owner = platform.bootstrap_owner()
        report_file = tmp_path / "phase9_report.md"
        res = run_marvel_seo_pilot(
            platform,
            owner,
            execution_backend="gemini",
            report_output_path=report_file,
        )

        # Verify all 6 steps + revision loop executed cleanly
        assert seen_ops == [
            "plan.decompose",
            "research.gather",
            "analysis.synthesize",
            "audit.fact_check",
            "analysis.synthesize",
            "audit.fact_check",
            "report.compile",
        ]
        assert len(res["stored_evidence"]) == len(PHASE9_MARVEL_SEO_LIVE_SOURCES)
        assert len(res["revision_history"]) == 1
        assert res["fact_check_report"]["verdict"] == "pass"
        assert res["human_approval_status"] == "pending_owner_review"
        assert res["auto_publish_blocked"] is True
        assert res["paid_billing_activated"] is False
        assert res["actual_cost_micros"] == 0
        assert res["virtual_trial_balance"] == 0
        assert res["audit_chain_valid"] is True
        assert res["token_usage"]["run_count"] == 7
        assert report_file.is_file()

        md = report_file.read_text(encoding="utf-8")
        assert fake_key not in md
        assert "pending_owner_review" in md
        assert "Competitor Analysis" in md
        assert "Keyword & Search Intent Analysis" in md
        assert "Fact Checking Results" in md
        assert "Agent Performance Report" in md
        assert "Actual Token Usage & API Cost" in md
        assert render_marvel_seo_pilot_markdown(res) == md
    finally:
        platform.close()
