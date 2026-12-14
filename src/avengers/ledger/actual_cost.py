"""Physically separate Actual Cost Ledger (integer micro-USD, $0.00 default cap)."""

from __future__ import annotations

from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.errors import SpendViolationError, ValidationError
from avengers.models import (
    Actor,
    AuditVisibility,
    ExecutionMode,
    new_id,
    require_strict_int,
    utc_now_iso,
)
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database


class ActualCostLedgerService:
    """Append-only recorder for real infrastructure/provider expenditure (never virtual credits)."""

    def __init__(self, db: Database, audit: AuditLogger, policy: PolicyEngine) -> None:
        self.db = db
        self.audit = audit
        self.policy = policy

    def record_cost(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        run_id: str,
        provider: str,
        model: str,
        execution_mode: ExecutionMode,
        operation: str,
        amount_micros: int,
        pricing_verified: bool,
        task_id: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        thoughts_tokens: int = 0,
        total_tokens: int | None = None,
        model_version: str | None = None,
        billing_tier: str = "local",
        response_id: str | None = None,
        currency: str = "USD",
        approval_id: str | None = None,
    ) -> str:
        """Record a real cost entry in micro-USD (1 USD = 1,000,000 micros)."""
        require_strict_int(amount_micros, "amount_micros")
        require_strict_int(input_tokens, "input_tokens")
        require_strict_int(output_tokens, "output_tokens")
        require_strict_int(thoughts_tokens, "thoughts_tokens")
        computed_total = (
            input_tokens + output_tokens + thoughts_tokens
            if total_tokens is None
            else require_strict_int(total_tokens, "total_tokens")
        )
        if (
            amount_micros < 0
            or input_tokens < 0
            or output_tokens < 0
            or thoughts_tokens < 0
            or computed_total < 0
        ):
            raise ValidationError("Cost and token usage values must be non-negative integers")
        if currency != "USD":
            raise ValidationError("Only USD actual cost accounting is supported in MVP")

        if amount_micros > 0:
            if not pricing_verified:
                self.audit.record(
                    event_type="security.spend_blocked",
                    actor_type=actor.actor_type,
                    actor_id=actor.actor_id,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    payload={"reason": "unverified_pricing_for_nonzero_cost", "provider": provider},
                )
                raise SpendViolationError(
                    "Cannot record non-zero actual cost with pricing_verified=False"
                )
            self.policy.enforce(
                actor=actor,
                workspace_id=workspace_id,
                action="model.live_paid_call",
                approval_id=approval_id,
                task_id=task_id,
                projected_cost_micros=amount_micros,
            )

        entry_id = new_id("cost")
        ts = utc_now_iso()
        effective_model_version = model_version or model
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO actual_cost_entries (
                    id, workspace_id, task_id, run_id, provider, model, execution_mode,
                    operation, input_tokens, output_tokens, currency, amount_micros,
                    pricing_verified, approval_id, recorded_at,
                    model_version, thoughts_tokens, total_tokens, billing_tier, response_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    entry_id,
                    workspace_id,
                    task_id,
                    run_id,
                    provider,
                    model,
                    str(execution_mode),
                    operation,
                    input_tokens,
                    output_tokens,
                    currency,
                    amount_micros,
                    1 if pricing_verified else 0,
                    approval_id,
                    ts,
                    effective_model_version,
                    thoughts_tokens,
                    computed_total,
                    billing_tier,
                    response_id,
                ),
            )

        self.audit.record(
            event_type="ledger.actual_cost.recorded",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "entry_id": entry_id,
                "provider": provider,
                "model": model,
                "model_version": effective_model_version,
                "execution_mode": str(execution_mode),
                "billing_tier": billing_tier,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "thoughts_tokens": thoughts_tokens,
                "total_tokens": computed_total,
                "currency": currency,
                "amount_micros": amount_micros,
                "pricing_verified": pricing_verified,
                "response_id": response_id,
            },
        )
        return entry_id

    def total_actual_cost_micros(self, workspace_id: str) -> int:
        row = self.db.connection.execute(
            """
            SELECT COALESCE(SUM(amount_micros), 0) AS total
            FROM actual_cost_entries
            WHERE workspace_id = ?;
            """,
            (workspace_id,),
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def token_usage_summary(self, workspace_id: str) -> dict[str, int]:
        """Return aggregate token consumption recorded separately from virtual credits."""
        row = self.db.connection.execute(
            """
            SELECT
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(thoughts_tokens), 0) AS thoughts_tokens,
                COALESCE(SUM(total_tokens), 0) AS total_tokens,
                COUNT(*) AS run_count
            FROM actual_cost_entries
            WHERE workspace_id = ?;
            """,
            (workspace_id,),
        ).fetchone()
        if row is None:
            return {
                "input_tokens": 0,
                "output_tokens": 0,
                "thoughts_tokens": 0,
                "total_tokens": 0,
                "run_count": 0,
            }
        return {
            "input_tokens": int(row["input_tokens"]),
            "output_tokens": int(row["output_tokens"]),
            "thoughts_tokens": int(row["thoughts_tokens"]),
            "total_tokens": int(row["total_tokens"]),
            "run_count": int(row["run_count"]),
        }

    def list_entries(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = self.db.connection.execute(
            """
            SELECT * FROM actual_cost_entries
            WHERE workspace_id = ?
            ORDER BY recorded_at ASC;
            """,
            (workspace_id,),
        ).fetchall()
        return [dict(r) for r in rows]
