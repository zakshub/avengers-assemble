"""Unified AvengersPlatform application facade wiring all governed subsystems."""

from __future__ import annotations

from pathlib import Path

from avengers.agents.contracts import ContractRegistry
from avengers.agents.runtime import IsolatedAgentRuntime
from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane, OwnerSessionManager
from avengers.economy.market import EconomyCompetitionService
from avengers.evaluation.scorer import EvaluationEngine
from avengers.evidence.store import EvidenceStore
from avengers.gateway.router import ModelGateway
from avengers.ledger.actual_cost import ActualCostLedgerService
from avengers.ledger.virtual import VirtualLedgerService
from avengers.models import Actor
from avengers.orchestrator.engine import OrchestratorService
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


class AvengersPlatform:
    """Single-process modular monolith entry point with durable SQLite WAL state."""

    def __init__(self, db_path: str | Path, *, owner_id: str = "zakshub") -> None:
        self.db_path = Path(db_path) if str(db_path) != ":memory:" else Path(":memory:")
        self.db = Database(db_path)
        self.db.migrate()
        self.audit = AuditLogger(self.db)
        self.sessions = OwnerSessionManager(owner_id=owner_id)
        self.control_plane = ControlPlane(self.db, self.audit, self.sessions)
        self.policy = PolicyEngine(self.db, self.audit, self.control_plane)
        self.contracts = ContractRegistry(self.db, self.audit, self.control_plane)
        self.vledger = VirtualLedgerService(self.db, self.audit, self.policy)
        self.actual_costs = ActualCostLedgerService(self.db, self.audit, self.policy)
        self.evidence = EvidenceStore(self.db, self.audit, self.control_plane, self.policy)
        self.gateway = ModelGateway(
            self.db, self.audit, self.control_plane, self.policy, self.actual_costs
        )
        self.orchestrator = OrchestratorService(
            self.db,
            self.audit,
            self.control_plane,
            self.policy,
            self.contracts,
            self.vledger,
        )
        self.runtime = IsolatedAgentRuntime(self.orchestrator, self.evidence, self.gateway)
        self.evaluation = EvaluationEngine(self.db, self.audit)
        self.market = EconomyCompetitionService(
            self.db,
            self.audit,
            self.control_plane,
            self.policy,
            self.contracts,
            self.orchestrator,
            self.evidence,
        )

    def bootstrap_owner(self) -> Actor:
        """Issue an owner actor and ensure the 4 default MVP contracts are registered."""
        owner = self.sessions.make_owner_actor()
        self.contracts.ensure_default_mvp_contracts(actor=owner)
        return owner

    def close(self) -> None:
        self.db.close()
