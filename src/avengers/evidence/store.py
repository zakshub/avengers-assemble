"""Governed Evidence & Provenance Store (ADR-0005).

Separates raw draft observations from Fact-Checker verified evidence and
human-approved canonical workspace memory. Rejects synthetic fixtures in live
workspaces and enforces domain-profile canon & copyright boundaries.
"""

from __future__ import annotations

import json
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import (
    NotFoundError,
    SyntheticDataBoundaryError,
    ValidationError,
    WorkspaceIsolationError,
)
from avengers.models import (
    GENERIC_EVIDENCE_CLASSES,
    MARVEL_CANON_CLASSES,
    Actor,
    AuditVisibility,
    EvidenceReviewStatus,
    RightsStatus,
    WorkspaceMode,
    canonical_json,
    new_id,
    parse_iso_utc,
    sha256_text,
    utc_now,
    utc_now_iso,
)
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


class EvidenceStore:
    """Workspace-isolated evidence repository with integrity hashing and promotion gates."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        control_plane: ControlPlane,
        policy: PolicyEngine,
    ) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane
        self.policy = policy

    def record_evidence(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        source_ref: str,
        origin_group: str,
        canon_class: str,
        rights_status: RightsStatus,
        excerpt: str,
        limitations: list[str],
        task_id: str | None = None,
        retrieved_at: str | None = None,
        valid_until: str | None = None,
        supersedes_id: str | None = None,
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Record a new draft EvidenceItem with computed SHA-256 integrity hash."""
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="evidence.propose",
            task_id=task_id,
        )
        ws = self.control_plane.get_workspace(workspace_id)
        if ws.workspace_mode == WorkspaceMode.LIVE and is_synthetic:
            raise SyntheticDataBoundaryError(
                "Synthetic fixture evidence cannot be written into a live workspace"
            )
        if not source_ref.strip() or not origin_group.strip() or not excerpt.strip():
            raise ValidationError("source_ref, origin_group, and excerpt must be non-empty")

        allowed_classes = (
            MARVEL_CANON_CLASSES
            if ws.domain_profile == "marvel_media"
            else GENERIC_EVIDENCE_CLASSES | MARVEL_CANON_CLASSES
        )
        if canon_class not in allowed_classes:
            raise ValidationError(
                f"Invalid canon_class '{canon_class}' for domain_profile '{ws.domain_profile}'"
            )

        if supersedes_id is not None:
            prev = self.get_evidence(workspace_id, supersedes_id, actor=actor)
            if prev["workspace_id"] != workspace_id:
                raise WorkspaceIsolationError("Cannot supersede evidence from another workspace")

        ev_id = new_id("ev")
        ts_retrieved = retrieved_at or utc_now_iso()
        integrity_hash = sha256_text(excerpt)
        created_at = utc_now_iso()

        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO evidence_items (
                    id, workspace_id, task_id, source_ref, origin_group, retrieved_at,
                    valid_until, canon_class, rights_status, excerpt, integrity_hash,
                    limitations_json, review_status, supersedes_id, is_synthetic,
                    recorded_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ev_id,
                    workspace_id,
                    task_id,
                    source_ref.strip(),
                    origin_group.strip(),
                    ts_retrieved,
                    valid_until,
                    canon_class,
                    str(rights_status),
                    excerpt,
                    integrity_hash,
                    canonical_json(limitations),
                    str(EvidenceReviewStatus.DRAFT),
                    supersedes_id,
                    1 if is_synthetic else 0,
                    actor.actor_id,
                    created_at,
                ),
            )
            if supersedes_id is not None:
                conn.execute(
                    "UPDATE evidence_items SET review_status = ? WHERE id = ?;",
                    (str(EvidenceReviewStatus.SUPERSEDED), supersedes_id),
                )

        self.audit.record(
            event_type="evidence.recorded",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "evidence_id": ev_id,
                "origin_group": origin_group.strip(),
                "canon_class": canon_class,
                "rights_status": str(rights_status),
                "integrity_hash": integrity_hash,
                "is_synthetic": is_synthetic,
            },
        )
        row = self.db.connection.execute(
            "SELECT * FROM evidence_items WHERE id = ? AND workspace_id = ?;",
            (ev_id, workspace_id),
        ).fetchone()
        assert row is not None
        return self._row_to_dict(row)

    def get_evidence(
        self,
        workspace_id: str,
        evidence_id: str,
        *,
        actor: Actor,
    ) -> dict[str, Any]:
        row = self.db.connection.execute(
            "SELECT * FROM evidence_items WHERE id = ?;", (evidence_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"EvidenceItem '{evidence_id}' not found")
        row_ws = str(row["workspace_id"])
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            target_workspace_id=row_ws,
            action="evidence.read",
        )
        return self._row_to_dict(row)

    def list_evidence(
        self,
        workspace_id: str,
        *,
        actor: Actor,
        task_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self.policy.enforce(actor=actor, workspace_id=workspace_id, action="evidence.read")
        if task_id is not None:
            rows = self.db.connection.execute(
                """
                SELECT * FROM evidence_items
                WHERE workspace_id = ? AND task_id = ?
                ORDER BY created_at ASC;
                """,
                (workspace_id, task_id),
            ).fetchall()
        else:
            rows = self.db.connection.execute(
                "SELECT * FROM evidence_items WHERE workspace_id = ? ORDER BY created_at ASC;",
                (workspace_id,),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def mark_review_status(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        evidence_id: str,
        status: EvidenceReviewStatus,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        """Update review status (`verified`, `contradicted`, `retired`) after independent review."""
        if status == EvidenceReviewStatus.PROMOTED:
            raise ValidationError("Use promote_to_memory() with human approval to promote evidence")
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="audit.emit_verdict",
            task_id=task_id,
        )
        item = self.get_evidence(workspace_id, evidence_id, actor=actor)
        if status == EvidenceReviewStatus.VERIFIED:
            if sha256_text(item["excerpt"]) != item["integrity_hash"]:
                raise ValidationError("Evidence integrity_hash mismatch; cannot verify")
            if item["rights_status"] in {
                str(RightsStatus.RESTRICTED),
                str(RightsStatus.UNKNOWN),
            }:
                raise ValidationError(
                    f"Cannot verify evidence with rights_status='{item['rights_status']}'"
                )
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE evidence_items SET review_status = ? WHERE id = ? AND workspace_id = ?;",
                (str(status), evidence_id, workspace_id),
            )
        self.audit.record(
            event_type="evidence.review_updated",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            payload={"evidence_id": evidence_id, "review_status": str(status)},
        )
        return self.get_evidence(workspace_id, evidence_id, actor=actor)

    def promote_to_memory(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        evidence_id: str,
        summary: str,
        approval_id: str,
    ) -> dict[str, Any]:
        """Promote Fact-Checker-verified evidence into canonical workspace_memory (Human Gate)."""
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="memory.promote_canonical",
            approval_id=approval_id,
        )
        item = self.get_evidence(workspace_id, evidence_id, actor=actor)
        if item["review_status"] != str(EvidenceReviewStatus.VERIFIED):
            raise ValidationError("Only Fact-Checker-verified evidence can be promoted to memory")
        if item["valid_until"] is not None and parse_iso_utc(item["valid_until"]) <= utc_now():
            raise ValidationError("Expired evidence cannot be promoted to canonical memory")

        mem_id = new_id("mem")
        ts = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO workspace_memory (
                    id, workspace_id, evidence_id, summary, promoted_by, approval_id, promoted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    mem_id,
                    workspace_id,
                    evidence_id,
                    summary.strip(),
                    actor.actor_id,
                    approval_id,
                    ts,
                ),
            )
            conn.execute(
                "UPDATE evidence_items SET review_status = ? WHERE id = ?;",
                (str(EvidenceReviewStatus.PROMOTED), evidence_id),
            )
        self.audit.record(
            event_type="memory.promoted",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={"memory_id": mem_id, "evidence_id": evidence_id},
        )
        return {
            "id": mem_id,
            "workspace_id": workspace_id,
            "evidence_id": evidence_id,
            "summary": summary.strip(),
            "promoted_by": actor.actor_id,
            "approval_id": approval_id,
            "promoted_at": ts,
        }

    def list_memory(self, workspace_id: str, *, actor: Actor) -> list[dict[str, Any]]:
        """List durable canonical workspace memory promoted with explicit human approval."""
        self.policy.enforce(actor=actor, workspace_id=workspace_id, action="evidence.read")
        rows = self.db.connection.execute(
            """
            SELECT m.*, e.source_ref, e.canon_class, e.origin_group, e.integrity_hash
            FROM workspace_memory m
            JOIN evidence_items e ON e.id = m.evidence_id
            WHERE m.workspace_id = ?
            ORDER BY m.promoted_at DESC;
            """,
            (workspace_id,),
        ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "workspace_id": str(r["workspace_id"]),
                "evidence_id": str(r["evidence_id"]),
                "summary": str(r["summary"]),
                "promoted_by": str(r["promoted_by"]),
                "approval_id": str(r["approval_id"]),
                "promoted_at": str(r["promoted_at"]),
                "source_ref": str(r["source_ref"]),
                "canon_class": str(r["canon_class"]),
                "origin_group": str(r["origin_group"]),
                "integrity_hash": str(r["integrity_hash"]),
            }
            for r in rows
        ]

    @staticmethod
    def _row_to_dict(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "workspace_id": str(row["workspace_id"]),
            "task_id": row["task_id"],
            "source_ref": str(row["source_ref"]),
            "origin_group": str(row["origin_group"]),
            "retrieved_at": str(row["retrieved_at"]),
            "valid_until": row["valid_until"],
            "canon_class": str(row["canon_class"]),
            "rights_status": str(row["rights_status"]),
            "excerpt": str(row["excerpt"]),
            "integrity_hash": str(row["integrity_hash"]),
            "limitations": json.loads(str(row["limitations_json"])),
            "review_status": str(row["review_status"]),
            "supersedes_id": row["supersedes_id"],
            "is_synthetic": bool(row["is_synthetic"]),
            "recorded_by": str(row["recorded_by"]),
            "created_at": str(row["created_at"]),
        }
