"""Provider-neutral ModelGateway with fail-closed $0.00 spend guard (ADR-0004).

Supports honest execution modes (`manual`, `deterministic_local`, `fixture_replay`,
and `live_provider`), explicit route allowlists, per-task failed-route tracking,
zero silent paid fallback, and pluggable GPT / Claude / Gemini adapter hooks.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane
from avengers.errors import (
    SpendViolationError,
    SyntheticDataBoundaryError,
    ValidationError,
)
from avengers.ledger.actual_cost import ActualCostLedgerService
from avengers.models import (
    Actor,
    ExecutionMode,
    WorkspaceMode,
    new_id,
    require_strict_int,
    sha256_canonical,
    utc_now_iso,
)
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


@dataclass(frozen=True)
class RoutePolicy:
    provider: str
    model: str
    execution_mode: ExecutionMode
    estimated_cost_micros: int = 0
    pricing_verified: bool = True
    enabled: bool = True


@dataclass(frozen=True)
class ModelRequest:
    workspace_id: str
    task_id: str | None
    role_id: str
    operation: str
    payload: dict[str, Any]
    provider: str
    model: str
    execution_mode: ExecutionMode
    approval_id: str | None = None
    is_synthetic: bool = False


@dataclass(frozen=True)
class ModelResponse:
    run_id: str
    provider: str
    model: str
    execution_mode: ExecutionMode
    output: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0
    actual_cost_micros: int = 0
    pricing_verified: bool = True
    is_synthetic: bool = False
    latency_ms: int = 0


class ModelProviderAdapter(Protocol):
    """Provider-neutral adapter contract (local, replay, or future approved GPT/Claude/Gemini)."""

    provider_name: str
    execution_mode: ExecutionMode

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        """Execute request and return dict containing `output`, optional token & cost metadata."""


class ModelGateway:
    """Centralized, fail-closed model router and actual cost recorder."""

    def __init__(
        self,
        db: Database,
        audit: AuditLogger,
        control_plane: ControlPlane,
        policy: PolicyEngine,
        actual_cost_ledger: ActualCostLedgerService,
    ) -> None:
        self.db = db
        self.audit = audit
        self.control_plane = control_plane
        self.policy = policy
        self.actual_cost_ledger = actual_cost_ledger
        self._adapters: dict[str, ModelProviderAdapter] = {}
        self._allowlist: dict[tuple[str, str], RoutePolicy] = {}
        self._failed_routes_by_task: dict[str, set[tuple[str, str]]] = {}

    def register_adapter(self, adapter: ModelProviderAdapter) -> None:
        self._adapters[adapter.provider_name] = adapter

    def allow_route(self, route: RoutePolicy) -> None:
        require_strict_int(route.estimated_cost_micros, "estimated_cost_micros")
        if route.estimated_cost_micros < 0:
            raise ValidationError("estimated_cost_micros cannot be negative")
        self._allowlist[(route.provider, route.model)] = route

    def dispatch(self, *, actor: Actor, request: ModelRequest) -> ModelResponse:
        """Validate policy, allowlist, and spend ceiling before calling any adapter."""
        ws = self.control_plane.get_workspace(request.workspace_id)
        if ws.workspace_mode == WorkspaceMode.LIVE and (
            request.is_synthetic or request.execution_mode == ExecutionMode.FIXTURE_REPLAY
        ):
            raise SyntheticDataBoundaryError(
                "fixture_replay or synthetic runs are blocked in live workspaces"
            )

        route_key = (request.provider, request.model)
        route = self._allowlist.get(route_key)
        if route is None or not route.enabled:
            self._record_denied_run(
                actor=actor,
                request=request,
                failure_class="route_not_allowlisted",
                reason=f"Route {request.provider}/{request.model} is not allowlisted or disabled",
            )
            raise SpendViolationError(
                f"Route '{request.provider}/{request.model}' is not allowlisted (fail closed)"
            )

        if route.execution_mode != request.execution_mode:
            self._record_denied_run(
                actor=actor,
                request=request,
                failure_class="execution_mode_mismatch",
                reason="Requested execution_mode does not match allowlisted route",
            )
            raise ValidationError("Requested execution_mode does not match allowlisted route")

        # Prevent repeating a failed route for the same task
        if request.task_id and route_key in self._failed_routes_by_task.get(request.task_id, set()):
            raise ValidationError(
                f"Route '{request.provider}/{request.model}' already failed for task "
                f"'{request.task_id}'; refusing repeated failed route"
            )

        # Fail closed on ambiguous pricing or unapproved paid usage BEFORE any provider call
        if request.execution_mode == ExecutionMode.LIVE_PROVIDER:
            if not route.pricing_verified:
                self._record_denied_run(
                    actor=actor,
                    request=request,
                    failure_class="ambiguous_pricing",
                    reason="Live provider pricing is unverified; failing closed",
                )
                raise SpendViolationError(
                    f"Pricing for '{request.provider}/{request.model}' is unverified (fail closed)"
                )
            if route.estimated_cost_micros > 0:
                self.policy.enforce(
                    actor=actor,
                    workspace_id=request.workspace_id,
                    action="model.live_paid_call",
                    approval_id=request.approval_id,
                    task_id=request.task_id,
                    projected_cost_micros=route.estimated_cost_micros,
                )

        adapter = self._adapters.get(request.provider)
        if adapter is None:
            self._record_denied_run(
                actor=actor,
                request=request,
                failure_class="provider_not_connected",
                reason=f"Provider adapter '{request.provider}' is not connected (no auto-mock)",
            )
            raise ValidationError(
                f"Provider '{request.provider}' is not connected; refusing silent mock substitution"
            )

        run_id = new_id("mrun")
        t0 = time.monotonic()
        try:
            raw = adapter.invoke(request)
        except Exception as exc:
            latency_ms = max(0, int((time.monotonic() - t0) * 1000))
            if request.task_id:
                self._failed_routes_by_task.setdefault(request.task_id, set()).add(route_key)
            self._persist_run(
                run_id=run_id,
                request=request,
                status="failed",
                failure_class=type(exc).__name__,
                cost_micros=0,
                latency_ms=latency_ms,
                output_hash=None,
            )
            self.audit.record(
                event_type="gateway.dispatch_failed",
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                workspace_id=request.workspace_id,
                task_id=request.task_id,
                payload={
                    "run_id": run_id,
                    "provider": request.provider,
                    "model": request.model,
                    "failure_class": type(exc).__name__,
                },
            )
            raise

        latency_ms = max(0, int((time.monotonic() - t0) * 1000))
        output = raw.get("output")
        if not isinstance(output, dict):
            raise ValidationError("Model adapter must return a structured dict under 'output'")
        input_tokens = require_strict_int(raw.get("input_tokens", 0), "input_tokens")
        output_tokens = require_strict_int(raw.get("output_tokens", 0), "output_tokens")
        actual_cost_micros = require_strict_int(
            raw.get("actual_cost_micros", 0), "actual_cost_micros"
        )
        pricing_verified = bool(raw.get("pricing_verified", route.pricing_verified))

        # Post-flight spend verification: reject surprise non-zero cost without approval
        if actual_cost_micros > 0 and (
            request.execution_mode != ExecutionMode.LIVE_PROVIDER or not request.approval_id
        ):
            self._persist_run(
                run_id=run_id,
                request=request,
                status="paused",
                failure_class="unexpected_nonzero_cost",
                cost_micros=actual_cost_micros,
                latency_ms=latency_ms,
                output_hash=None,
            )
            raise SpendViolationError(
                f"Post-flight cost {actual_cost_micros} micros reported without live paid approval"
            )

        self.actual_cost_ledger.record_cost(
            actor=actor,
            workspace_id=request.workspace_id,
            task_id=request.task_id,
            run_id=run_id,
            provider=request.provider,
            model=request.model,
            execution_mode=request.execution_mode,
            operation=request.operation,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            amount_micros=actual_cost_micros,
            pricing_verified=pricing_verified,
            approval_id=request.approval_id,
        )
        out_hash = sha256_canonical(output)
        self._persist_run(
            run_id=run_id,
            request=request,
            status="succeeded",
            failure_class=None,
            cost_micros=actual_cost_micros,
            latency_ms=latency_ms,
            output_hash=out_hash,
        )
        return ModelResponse(
            run_id=run_id,
            provider=request.provider,
            model=request.model,
            execution_mode=request.execution_mode,
            output=output,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            actual_cost_micros=actual_cost_micros,
            pricing_verified=pricing_verified,
            is_synthetic=request.is_synthetic,
            latency_ms=latency_ms,
        )

    def compare_candidates(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str | None,
        role_id: str,
        operation: str,
        payload: dict[str, Any],
        routes: list[tuple[str, str, ExecutionMode]],
        is_synthetic: bool = False,
    ) -> list[ModelResponse]:
        """Run independent candidate models/adapters on identical input for side-by-side eval."""
        responses: list[ModelResponse] = []
        for provider, model, mode in routes:
            req = ModelRequest(
                workspace_id=workspace_id,
                task_id=task_id,
                role_id=role_id,
                operation=operation,
                payload=payload,
                provider=provider,
                model=model,
                execution_mode=mode,
                is_synthetic=is_synthetic,
            )
            responses.append(self.dispatch(actor=actor, request=req))
        return responses

    def _record_denied_run(
        self,
        *,
        actor: Actor,
        request: ModelRequest,
        failure_class: str,
        reason: str,
    ) -> None:
        run_id = new_id("mrun")
        self._persist_run(
            run_id=run_id,
            request=request,
            status="denied",
            failure_class=failure_class,
            cost_micros=0,
            latency_ms=0,
            output_hash=None,
        )
        self.audit.record(
            event_type="security.spend_blocked",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=request.workspace_id,
            task_id=request.task_id,
            payload={
                "run_id": run_id,
                "provider": request.provider,
                "model": request.model,
                "failure_class": failure_class,
                "reason": reason,
            },
        )

    def _persist_run(
        self,
        *,
        run_id: str,
        request: ModelRequest,
        status: str,
        failure_class: str | None,
        cost_micros: int,
        latency_ms: int,
        output_hash: str | None,
    ) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO model_runs (
                    id, workspace_id, task_id, role_id, provider, model, execution_mode,
                    status, failure_class, is_synthetic, cost_micros, latency_ms,
                    output_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run_id,
                    request.workspace_id,
                    request.task_id,
                    request.role_id,
                    request.provider,
                    request.model,
                    str(request.execution_mode),
                    status,
                    failure_class,
                    1 if request.is_synthetic else 0,
                    cost_micros,
                    latency_ms,
                    output_hash,
                    utc_now_iso(),
                ),
            )
