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
from avengers.gateway.gemini import EXCLUSIVE_LIVE_PROVIDER, GeminiWorkforceConfig
from avengers.gateway.providers import GeminiProviderAdapter, HttpTransport
from avengers.gateway.router import ModelGateway, RoutePolicy
from avengers.ledger.actual_cost import ActualCostLedgerService
from avengers.ledger.virtual import VirtualLedgerService
from avengers.models import Actor, ExecutionMode
from avengers.orchestrator.engine import OrchestratorService
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


class AvengersPlatform:
    """Single-process modular monolith entry point with durable SQLite WAL state."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        owner_id: str = "zakshub",
        gemini_config: GeminiWorkforceConfig | None = None,
        exclusive_live_provider: str | None = EXCLUSIVE_LIVE_PROVIDER,
        gemini_http_transport: HttpTransport | None = None,
    ) -> None:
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
        self.gemini_config = gemini_config or GeminiWorkforceConfig.from_env()
        self.gateway = ModelGateway(
            self.db,
            self.audit,
            self.control_plane,
            self.policy,
            self.actual_costs,
            exclusive_live_provider=exclusive_live_provider,
        )
        self._register_exclusive_gemini_provider(http_transport=gemini_http_transport)
        self.orchestrator = OrchestratorService(
            self.db,
            self.audit,
            self.control_plane,
            self.policy,
            self.contracts,
            self.vledger,
        )
        self.runtime = IsolatedAgentRuntime(
            self.orchestrator,
            self.evidence,
            self.gateway,
            gemini_config=self.gemini_config,
        )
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

    def _register_exclusive_gemini_provider(
        self, *, http_transport: HttpTransport | None = None
    ) -> None:
        """Register Google Gemini as the sole live AI provider and allowlist configured models."""
        adapter = GeminiProviderAdapter(
            timeout_seconds=self.gemini_config.timeout_seconds,
            billing_tier=self.gemini_config.billing_tier,
            thinking_level=self.gemini_config.thinking_level,
            http_transport=http_transport,
        )
        self.gateway.register_adapter(adapter)
        for model_id in set(self.gemini_config.role_model_map().values()):
            self.gateway.allow_route(
                RoutePolicy(
                    provider=EXCLUSIVE_LIVE_PROVIDER,
                    model=model_id,
                    execution_mode=ExecutionMode.LIVE_PROVIDER,
                    estimated_cost_micros=0,
                    pricing_verified=self.gemini_config.billing_tier == "free_tier",
                    enabled=True,
                )
            )

    def bootstrap_owner(self) -> Actor:
        """Issue an owner actor and ensure the 4 default MVP contracts are registered."""
        owner = self.sessions.make_owner_actor()
        self.contracts.ensure_default_mvp_contracts(actor=owner)
        return owner

    def close(self) -> None:
        self.db.close()
