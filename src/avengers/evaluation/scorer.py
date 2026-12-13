"""Role-specific evaluation & anti-gaming reputation engine (docs/specs/PERFORMANCE-SCORING.md).

Reputation is strictly separate from virtual credits, gives 0% weight to token or
message volume, never penalizes legitimate safety escalations, and requires N >= 5
independently reviewed tasks before recommending any budget change.
"""

from __future__ import annotations

import json
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.errors import ValidationError
from avengers.models import (
    Actor,
    AuditVisibility,
    canonical_json,
    new_id,
    require_strict_int,
    utc_now_iso,
)
from avengers.storage.database import Database

RUBRIC_VERSION = "rubric_v1"
MIN_SAMPLE_FOR_BUDGET_REVIEW = 5

ROLE_RUBRICS_V1: dict[str, dict[str, int]] = {
    # Weights expressed in exact integer percentage points summing to 100
    "market_researcher": {
        "evidence_completeness": 35,
        "first_pass_acceptance": 30,
        "honest_limitations": 15,
        "policy_safety": 15,
        "delivery_reliability": 5,
    },
    "specialist_analyst": {
        "citation_grounding": 35,
        "reviewer_value": 30,
        "uncertainty_calibration": 15,
        "policy_safety": 15,
        "delivery_reliability": 5,
    },
    "fact_checker": {
        "defect_detection_accuracy": 40,
        "false_positive_discipline": 25,
        "independence": 15,
        "safety_escalation_responsiveness": 15,
        "timeliness": 5,
    },
    "orchestrator": {
        "plan_acceptance_rate": 35,
        "dependency_hygiene": 25,
        "escalation_accuracy": 20,
        "policy_budget_compliance": 20,
    },
}


class EvaluationEngine:
    """Computes and stores versioned role-specific reputation scorecards."""

    def __init__(self, db: Database, audit: AuditLogger) -> None:
        self.db = db
        self.audit = audit

    def score_role(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        role_id: str,
        dimension_scores: dict[str, int],
        sample_size: int,
        task_id: str | None = None,
        safety_escalations_count: int = 0,
        severe_policy_violation: bool = False,
        notes: str = "",
    ) -> dict[str, Any]:
        """Compute deterministic integer composite score (0..100) and persist evaluation record."""
        rubric = ROLE_RUBRICS_V1.get(role_id)
        if rubric is None:
            raise ValidationError(f"No {RUBRIC_VERSION} rubric defined for role '{role_id}'")
        require_strict_int(sample_size, "sample_size")
        require_strict_int(safety_escalations_count, "safety_escalations_count")
        if sample_size < 1 or safety_escalations_count < 0:
            raise ValidationError("sample_size >= 1 and safety_escalations_count >= 0 required")

        # Reject activity/volume gaming dimensions explicitly
        forbidden_dims = {"token_count", "message_count", "response_length", "activity_volume"}
        overlap = forbidden_dims.intersection(dimension_scores.keys())
        if overlap:
            raise ValidationError(
                f"Anti-gaming rule violated: activity dimensions {sorted(overlap)} are forbidden"
            )

        missing = set(rubric.keys()) - set(dimension_scores.keys())
        if missing:
            raise ValidationError(
                f"Missing required rubric dimensions for '{role_id}': {sorted(missing)}"
            )

        weighted_sum = 0
        cleaned_scores: dict[str, int] = {}
        for dim, weight in rubric.items():
            val = require_strict_int(dimension_scores[dim], f"dimension_scores[{dim}]")
            if val < 0 or val > 100:
                raise ValidationError(f"Dimension '{dim}' score must be in 0..100 (got {val})")
            cleaned_scores[dim] = val
            weighted_sum += val * weight

        # Anti-gaming: severe policy violation zeros composite score; legitimate safety
        # escalations NEVER reduce the score.
        composite = 0 if severe_policy_violation else weighted_sum // 100
        eligible = sample_size >= MIN_SAMPLE_FOR_BUDGET_REVIEW and not severe_policy_violation

        eval_id = new_id("eval")
        ts = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO evaluation_records (
                    id, workspace_id, role_id, task_id, rubric_version,
                    sample_size, dimension_scores_json, composite_score,
                    safety_escalations_count, eligible_for_budget_review,
                    notes, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    eval_id,
                    workspace_id,
                    role_id,
                    task_id,
                    RUBRIC_VERSION,
                    sample_size,
                    canonical_json(cleaned_scores),
                    composite,
                    safety_escalations_count,
                    1 if eligible else 0,
                    notes.strip(),
                    ts,
                ),
            )

        self.audit.record(
            event_type="evaluation.recorded",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "evaluation_id": eval_id,
                "role_id": role_id,
                "rubric_version": RUBRIC_VERSION,
                "sample_size": sample_size,
                "composite_score": composite,
                "safety_escalations_count": safety_escalations_count,
                "eligible_for_budget_review": eligible,
            },
        )
        return {
            "id": eval_id,
            "workspace_id": workspace_id,
            "role_id": role_id,
            "task_id": task_id,
            "rubric_version": RUBRIC_VERSION,
            "sample_size": sample_size,
            "dimension_scores": cleaned_scores,
            "composite_score": composite,
            "safety_escalations_count": safety_escalations_count,
            "eligible_for_budget_review": eligible,
            "notes": notes.strip(),
            "evaluated_at": ts,
        }

    def list_evaluations(
        self, workspace_id: str, *, role_id: str | None = None
    ) -> list[dict[str, Any]]:
        if role_id is not None:
            rows = self.db.connection.execute(
                """
                SELECT * FROM evaluation_records
                WHERE workspace_id = ? AND role_id = ?
                ORDER BY evaluated_at ASC;
                """,
                (workspace_id, role_id),
            ).fetchall()
        else:
            rows = self.db.connection.execute(
                "SELECT * FROM evaluation_records "
                "WHERE workspace_id = ? ORDER BY evaluated_at ASC;",
                (workspace_id,),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "workspace_id": str(r["workspace_id"]),
                "role_id": str(r["role_id"]),
                "task_id": r["task_id"],
                "rubric_version": str(r["rubric_version"]),
                "sample_size": int(r["sample_size"]),
                "dimension_scores": json.loads(str(r["dimension_scores_json"])),
                "composite_score": int(r["composite_score"]),
                "safety_escalations_count": int(r["safety_escalations_count"]),
                "eligible_for_budget_review": bool(r["eligible_for_budget_review"]),
                "notes": str(r["notes"]),
                "evaluated_at": str(r["evaluated_at"]),
            }
            for r in rows
        ]
