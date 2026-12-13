"""Versioned AgentContract registry with rollback and default 4-agent MVP subset (Issue #2)."""

from __future__ import annotations

import json
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import NotFoundError, ValidationError
from avengers.models import (
    Actor,
    AgentContract,
    canonical_json,
    new_id,
    require_strict_int,
    utc_now_iso,
)
from avengers.storage.database import Database


def default_mvp_contracts(human_owner: str = "zakshub") -> list[AgentContract]:
    """Return the minimal 4-role MVP contracts declared in docs/specs/AGENT-CONTRACTS.md."""
    return [
        AgentContract(
            id="ctr_orchestrator_v1",
            role_id="orchestrator",
            version=1,
            purpose="Decompose human-approved goals into bounded task DAGs and assign work.",
            human_owner=human_owner,
            allowed_task_types=("plan.decompose", "task.assign", "packet.compile"),
            allowed_tools=("workspace.read", "task.propose", "task.assign"),
            read_scopes=("workspace", "goals", "tasks"),
            write_scopes=("tasks.proposed", "tasks.assigned"),
            paid_spend_ceiling_micros=0,
            max_attempts=2,
            max_revisions=2,
        ),
        AgentContract(
            id="ctr_market_researcher_v1",
            role_id="market_researcher",
            version=1,
            purpose="Collect bounded evidence from approved sources with full provenance.",
            human_owner=human_owner,
            allowed_task_types=("research.gather",),
            allowed_tools=("workspace.read", "source.ingest_approved", "evidence.propose"),
            read_scopes=("workspace", "approved_sources"),
            write_scopes=("evidence.draft", "tasks.submitted"),
            paid_spend_ceiling_micros=0,
            max_attempts=2,
            max_revisions=2,
        ),
        AgentContract(
            id="ctr_specialist_analyst_v1",
            role_id="specialist_analyst",
            version=1,
            purpose="Synthesize evidence into a cited competitive & topic opportunity matrix.",
            human_owner=human_owner,
            allowed_task_types=("analysis.synthesize",),
            allowed_tools=("workspace.read", "evidence.read"),
            read_scopes=("workspace", "evidence"),
            write_scopes=("tasks.submitted",),
            paid_spend_ceiling_micros=0,
            max_attempts=2,
            max_revisions=2,
        ),
        AgentContract(
            id="ctr_fact_checker_v1",
            role_id="fact_checker",
            version=1,
            purpose="Independently audit claims against evidence, hashes, canon, and rights.",
            human_owner=human_owner,
            allowed_task_types=("audit.fact_check",),
            allowed_tools=("workspace.read", "evidence.read", "audit.emit_verdict"),
            read_scopes=("workspace", "evidence", "tasks.submitted"),
            write_scopes=("evidence.verified", "tasks.review"),
            paid_spend_ceiling_micros=0,
            max_attempts=2,
            max_revisions=2,
        ),
    ]


class ContractRegistry:
    """Owner-governed versioned AgentContract persistence with rollback support."""

    def __init__(self, db: Database, audit: AuditLogger, control_plane: ControlPlane) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane

    def register_contract(self, *, actor: Actor, contract: AgentContract) -> AgentContract:
        self.control_plane.require_owner(actor, action="contract.register")
        require_strict_int(contract.paid_spend_ceiling_micros, "paid_spend_ceiling_micros")
        if contract.paid_spend_ceiling_micros < 0:
            raise ValidationError("paid_spend_ceiling_micros cannot be negative")
        if not contract.role_id.strip():
            raise ValidationError("role_id must be non-empty")

        ctr_id = contract.id or new_id("ctr")
        with self.db.transaction() as conn:
            if contract.active:
                conn.execute(
                    "UPDATE agent_contracts SET active = 0 WHERE role_id = ?;",
                    (contract.role_id,),
                )
            conn.execute(
                """
                INSERT INTO agent_contracts (
                    id, role_id, version, purpose, human_owner,
                    allowed_task_types_json, allowed_tools_json,
                    read_scopes_json, write_scopes_json,
                    paid_spend_ceiling_micros, max_attempts, max_revisions,
                    active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ctr_id,
                    contract.role_id,
                    contract.version,
                    contract.purpose,
                    contract.human_owner,
                    canonical_json(list(contract.allowed_task_types)),
                    canonical_json(list(contract.allowed_tools)),
                    canonical_json(list(contract.read_scopes)),
                    canonical_json(list(contract.write_scopes)),
                    contract.paid_spend_ceiling_micros,
                    contract.max_attempts,
                    contract.max_revisions,
                    1 if contract.active else 0,
                    contract.created_at or utc_now_iso(),
                ),
            )
        self.audit.record(
            event_type="contract.registered",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            payload={
                "role_id": contract.role_id,
                "version": contract.version,
                "allowed_tools": list(contract.allowed_tools),
                "paid_spend_ceiling_micros": contract.paid_spend_ceiling_micros,
            },
        )
        return self.get_active_contract(contract.role_id)

    def ensure_default_mvp_contracts(self, *, actor: Actor) -> list[AgentContract]:
        """Idempotently register the 4 MVP agent contracts if not already present."""
        self.control_plane.require_owner(actor, action="contract.register")
        registered: list[AgentContract] = []
        for contract in default_mvp_contracts(human_owner=actor.actor_id):
            existing = self.db.connection.execute(
                "SELECT id FROM agent_contracts WHERE role_id = ? AND version = ?;",
                (contract.role_id, contract.version),
            ).fetchone()
            if existing is None:
                registered.append(self.register_contract(actor=actor, contract=contract))
            else:
                registered.append(self.get_active_contract(contract.role_id))
        return registered

    def rollback_contract(
        self, *, actor: Actor, role_id: str, target_version: int
    ) -> AgentContract:
        """Activate a previously stored version of an agent contract (Principle 7: Reversible)."""
        self.control_plane.require_owner(actor, action="contract.rollback")
        row = self.db.connection.execute(
            "SELECT id FROM agent_contracts WHERE role_id = ? AND version = ?;",
            (role_id, target_version),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Contract {role_id} v{target_version} not found")
        with self.db.transaction() as conn:
            conn.execute("UPDATE agent_contracts SET active = 0 WHERE role_id = ?;", (role_id,))
            conn.execute(
                "UPDATE agent_contracts SET active = 1 WHERE role_id = ? AND version = ?;",
                (role_id, target_version),
            )
        self.audit.record(
            event_type="contract.rolled_back",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            payload={"role_id": role_id, "target_version": target_version},
        )
        return self.get_active_contract(role_id)

    def get_active_contract(self, role_id: str) -> AgentContract:
        row = self.db.connection.execute(
            """
            SELECT * FROM agent_contracts
            WHERE role_id = ? AND active = 1
            ORDER BY version DESC LIMIT 1;
            """,
            (role_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"No active AgentContract found for role '{role_id}'")
        return self._row_to_contract(row)

    def list_active_contracts(self) -> list[AgentContract]:
        rows = self.db.connection.execute(
            "SELECT * FROM agent_contracts WHERE active = 1 ORDER BY role_id ASC;"
        ).fetchall()
        return [self._row_to_contract(r) for r in rows]

    @staticmethod
    def _row_to_contract(row: Any) -> AgentContract:
        return AgentContract(
            id=str(row["id"]),
            role_id=str(row["role_id"]),
            version=int(row["version"]),
            purpose=str(row["purpose"]),
            human_owner=str(row["human_owner"]),
            allowed_task_types=tuple(json.loads(str(row["allowed_task_types_json"]))),
            allowed_tools=tuple(json.loads(str(row["allowed_tools_json"]))),
            read_scopes=tuple(json.loads(str(row["read_scopes_json"]))),
            write_scopes=tuple(json.loads(str(row["write_scopes_json"]))),
            paid_spend_ceiling_micros=int(row["paid_spend_ceiling_micros"]),
            max_attempts=int(row["max_attempts"]),
            max_revisions=int(row["max_revisions"]),
            active=bool(row["active"]),
            created_at=str(row["created_at"]),
        )
