"""Competitive bidding and non-consensus multi-candidate evaluation (Issue #23).

Implements bounded task bids and independent candidate competition where
consensus is NEVER treated as proof: every candidate is audited independently
against stored workspace evidence.
"""

from __future__ import annotations

import json
from typing import Any

from avengers.agents.contracts import ContractRegistry
from avengers.agents.worker_entry import execute_deterministic_operation
from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import NotFoundError, PolicyDeniedError, ValidationError
from avengers.evidence.store import EvidenceStore
from avengers.models import (
    Actor,
    ActorType,
    AuditVisibility,
    canonical_json,
    new_id,
    require_strict_int,
    utc_now_iso,
)
from avengers.orchestrator.engine import OrchestratorService
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


class EconomyCompetitionService:
    """Manages bounded competitive bids and evidence-based candidate competitions."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        control_plane: ControlPlane,
        policy: PolicyEngine,
        contracts: ContractRegistry,
        orchestrator: OrchestratorService,
        evidence: EvidenceStore,
    ) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane
        self.policy = policy
        self.contracts = contracts
        self.orchestrator = orchestrator
        self.evidence = evidence

    def submit_bid(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        proposed_credits: int,
        estimated_seconds: int,
        expected_quality_notes: str,
        risk_notes: str = "",
    ) -> dict[str, Any]:
        """Allow an eligible contracted agent to submit a bounded bid on a task."""
        require_strict_int(proposed_credits, "proposed_credits")
        require_strict_int(estimated_seconds, "estimated_seconds")
        if proposed_credits < 0 or estimated_seconds <= 0:
            raise ValidationError("proposed_credits >= 0 and estimated_seconds > 0 required")
        if not expected_quality_notes.strip():
            raise ValidationError("Bid must include expected_quality_notes")
        if actor.actor_type != ActorType.AGENT or not actor.role_id:
            raise ValidationError("Only a registered agent role may submit a competitive bid")

        self.policy.enforce(
            actor=actor, workspace_id=workspace_id, action="workspace.read", task_id=task_id
        )
        task = self.orchestrator.get_task(workspace_id, task_id)
        contract = self.contracts.get_active_contract(actor.role_id)
        if task["task_type"] not in contract.allowed_task_types:
            raise PolicyDeniedError(
                f"Role '{actor.role_id}' is not permitted to bid on '{task['task_type']}'",
                action="task.bid",
                code="bid_role_ineligible",
            )
        if task["bounty_credits"] > 0 and proposed_credits > int(task["bounty_credits"]):
            raise ValidationError(
                f"Bid ({proposed_credits} cr) cannot exceed task bounty ceiling "
                f"({task['bounty_credits']} cr)"
            )

        bid_id = new_id("bid")
        ts = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO task_bids (
                    id, workspace_id, task_id, bidder_role_id, proposed_credits,
                    estimated_seconds, expected_quality_notes, risk_notes,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'submitted', ?);
                """,
                (
                    bid_id,
                    workspace_id,
                    task_id,
                    actor.role_id,
                    proposed_credits,
                    estimated_seconds,
                    expected_quality_notes.strip(),
                    risk_notes.strip(),
                    ts,
                ),
            )
        self.audit.record(
            event_type="economy.bid_submitted",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "bid_id": bid_id,
                "bidder_role_id": actor.role_id,
                "proposed_credits": proposed_credits,
                "estimated_seconds": estimated_seconds,
            },
        )
        return self.get_bid(workspace_id, bid_id)

    def select_bid(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        bid_id: str,
        rationale: str,
    ) -> dict[str, Any]:
        """Orchestrator or Human Owner selects one winning bid and rejects competing bids."""
        if actor.actor_type == ActorType.HUMAN_OWNER:
            self.control_plane.require_owner(actor, action="bid.select", workspace_id=workspace_id)
        else:
            self.policy.enforce(
                actor=actor, workspace_id=workspace_id, action="task.assign", task_id=task_id
            )
        if not rationale.strip():
            raise ValidationError("Bid selection requires a non-empty rationale")
        bid = self.get_bid(workspace_id, bid_id)
        if bid["task_id"] != task_id:
            raise ValidationError("Bid does not belong to specified task_id")

        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE task_bids SET status = 'rejected'
                WHERE workspace_id = ? AND task_id = ? AND id != ?;
                """,
                (workspace_id, task_id, bid_id),
            )
            conn.execute(
                """
                UPDATE task_bids SET status = 'selected', selected_by = ?
                WHERE id = ? AND workspace_id = ?;
                """,
                (actor.actor_id, bid_id, workspace_id),
            )
        self.audit.record(
            event_type="economy.bid_selected",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"bid_id": bid_id, "rationale": rationale.strip()},
        )
        return self.get_bid(workspace_id, bid_id)

    def list_bids(self, workspace_id: str, task_id: str) -> list[dict[str, Any]]:
        rows = self.db.connection.execute(
            """
            SELECT * FROM task_bids
            WHERE workspace_id = ? AND task_id = ?
            ORDER BY proposed_credits ASC, estimated_seconds ASC;
            """,
            (workspace_id, task_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_bid(self, workspace_id: str, bid_id: str) -> dict[str, Any]:
        row = self.db.connection.execute(
            "SELECT * FROM task_bids WHERE id = ? AND workspace_id = ?;",
            (bid_id, workspace_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Bid '{bid_id}' not found in workspace '{workspace_id}'")
        return dict(row)

    def evaluate_competition(
        self,
        *,
        judge_actor: Actor,
        workspace_id: str,
        task_id: str,
        candidates: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Independently audit 2+ candidate answers against evidence (consensus is NOT proof).

        Even if a majority of candidates agree on an uncited or invalid claim, they fail
        audit; only verified evidence-backed candidates can win.
        """
        if len(candidates) < 2:
            raise ValidationError("Competition requires at least 2 independent candidates")
        if judge_actor.actor_type == ActorType.AGENT:
            self.policy.enforce(
                actor=judge_actor,
                workspace_id=workspace_id,
                action="audit.emit_verdict",
                task_id=task_id,
            )
        else:
            self.control_plane.require_owner(
                judge_actor, action="competition.judge", workspace_id=workspace_id
            )

        ws = self.control_plane.get_workspace(workspace_id)
        stored_evidence = self.evidence.list_evidence(workspace_id, actor=judge_actor)

        evaluations: list[dict[str, Any]] = []
        for cand in candidates:
            cid = str(cand["candidate_id"])
            provider = str(cand.get("provider", "unknown"))
            model = str(cand.get("model", "unknown"))
            output = cand.get("output", {})
            audit_res = execute_deterministic_operation(
                "audit.fact_check",
                {
                    "target_task_id": task_id,
                    "target_output": output,
                    "stored_evidence": stored_evidence,
                    "domain_profile": ws.domain_profile,
                },
            )["output"]
            checked = audit_res["checked_claims"]
            supported_count = sum(1 for c in checked if c["status"] == "supported")
            defect_count = len(audit_res["correction_criteria"])
            passed = audit_res["verdict"] == "pass" and supported_count > 0
            # Deterministic evidence score: passing candidates ranked by verified support count
            score = (100 if passed else 0) + (supported_count * 10) - (defect_count * 25)
            evaluations.append(
                {
                    "candidate_id": cid,
                    "provider": provider,
                    "model": model,
                    "verdict": audit_res["verdict"],
                    "passed": passed,
                    "supported_claims": supported_count,
                    "defect_count": defect_count,
                    "safety_flags": audit_res["safety_flags"],
                    "score": max(0, score),
                }
            )

        passing = [e for e in evaluations if e["passed"]]
        passing.sort(
            key=lambda e: (-int(e["score"]), -int(e["supported_claims"]), e["candidate_id"])
        )
        winner_id = passing[0]["candidate_id"] if passing else None

        comp_id = new_id("comp")
        ts = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO competition_runs (
                    id, workspace_id, task_id, rubric_version, candidates_json,
                    evaluations_json, winner_candidate_id, judge_role_id,
                    consensus_not_proof_verified, created_at
                ) VALUES (?, ?, ?, 'rubric_v1', ?, ?, ?, ?, 1, ?);
                """,
                (
                    comp_id,
                    workspace_id,
                    task_id,
                    canonical_json(candidates),
                    canonical_json(evaluations),
                    winner_id,
                    judge_actor.role_id or judge_actor.actor_id,
                    ts,
                ),
            )

        self.audit.record(
            event_type="economy.competition_evaluated",
            actor_type=judge_actor.actor_type,
            actor_id=judge_actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "competition_id": comp_id,
                "candidate_count": len(candidates),
                "winner_candidate_id": winner_id,
                "consensus_not_proof": True,
            },
        )
        return {
            "id": comp_id,
            "workspace_id": workspace_id,
            "task_id": task_id,
            "winner_candidate_id": winner_id,
            "evaluations": evaluations,
            "consensus_not_proof_verified": True,
            "created_at": ts,
        }

    def list_competitions(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = self.db.connection.execute(
            "SELECT * FROM competition_runs WHERE workspace_id = ? ORDER BY created_at ASC;",
            (workspace_id,),
        ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "workspace_id": str(r["workspace_id"]),
                "task_id": str(r["task_id"]),
                "rubric_version": str(r["rubric_version"]),
                "winner_candidate_id": r["winner_candidate_id"],
                "evaluations": json.loads(str(r["evaluations_json"])),
                "consensus_not_proof_verified": bool(r["consensus_not_proof_verified"]),
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]
