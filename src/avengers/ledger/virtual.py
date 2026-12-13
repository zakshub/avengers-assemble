"""Integer double-entry Virtual Credit Ledger (ADR-0003 & docs/specs/VIRTUAL-LEDGER.md).

Virtual credits have zero cash value (`non_monetary = 1`) and are physically
separated from actual infrastructure/API expenditure.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from avengers.audit.logger import AuditLogger
from avengers.errors import (
    IdempotencyConflictError,
    InsufficientCreditsError,
    NotFoundError,
    UnbalancedLedgerError,
    ValidationError,
)
from avengers.models import (
    Actor,
    AuditVisibility,
    LedgerPostingInput,
    new_id,
    require_strict_int,
    sha256_canonical,
    utc_now_iso,
)
from avengers.policy.engine import PolicyEngine
from avengers.storage.database import Database

_NON_OVERDRAFT_ACCOUNT_TYPES: frozenset[str] = frozenset({"budget", "escrow"})


class VirtualLedgerService:
    """Append-only double-entry virtual credit accounting engine."""

    def __init__(self, db: Database, audit: AuditLogger, policy: PolicyEngine) -> None:
        self.db = db
        self.audit = audit
        self.policy = policy

    def ensure_workspace_accounts(
        self,
        workspace_id: str,
        extra_agent_roles: Sequence[str] = (),
    ) -> dict[str, str]:
        """Ensure core workspace virtual accounts exist (all marked non_monetary = 1)."""
        defaults: list[tuple[str, str]] = [
            ("treasury_pool", "treasury"),
            ("workspace_budget", "budget"),
            ("task_escrow", "escrow"),
            ("operating_sink", "sink"),
        ]
        for role in extra_agent_roles:
            defaults.append((f"agent:{role}", "agent"))

        created_at = utc_now_iso()
        mapping: dict[str, str] = {}
        with self.db.transaction() as conn:
            for code, acct_type in defaults:
                row = conn.execute(
                    """
                    SELECT id FROM virtual_accounts
                    WHERE workspace_id = ? AND account_code = ?;
                    """,
                    (workspace_id, code),
                ).fetchone()
                if row is None:
                    acct_id = new_id("vacc")
                    conn.execute(
                        """
                        INSERT INTO virtual_accounts (
                            id, workspace_id, account_code, account_type, non_monetary, created_at
                        ) VALUES (?, ?, ?, ?, 1, ?);
                        """,
                        (acct_id, workspace_id, code, acct_type, created_at),
                    )
                    mapping[code] = acct_id
                else:
                    mapping[code] = str(row["id"])
        return mapping

    def get_balance(self, workspace_id: str, account_code: str) -> int:
        row = self.db.connection.execute(
            """
            SELECT COALESCE(SUM(p.amount_credits), 0) AS bal
            FROM virtual_accounts a
            LEFT JOIN virtual_ledger_postings p ON p.account_id = a.id
            WHERE a.workspace_id = ? AND a.account_code = ?;
            """,
            (workspace_id, account_code),
        ).fetchone()
        return int(row["bal"]) if row is not None else 0

    def get_workspace_balances(self, workspace_id: str) -> dict[str, int]:
        rows = self.db.connection.execute(
            """
            SELECT a.account_code, COALESCE(SUM(p.amount_credits), 0) AS bal
            FROM virtual_accounts a
            LEFT JOIN virtual_ledger_postings p ON p.account_id = a.id
            WHERE a.workspace_id = ?
            GROUP BY a.account_code
            ORDER BY a.account_code ASC;
            """,
            (workspace_id,),
        ).fetchall()
        return {str(r["account_code"]): int(r["bal"]) for r in rows}

    def trial_balance(self, workspace_id: str) -> int:
        """Return sum of all virtual postings in workspace (must always equal 0)."""
        row = self.db.connection.execute(
            """
            SELECT COALESCE(SUM(amount_credits), 0) AS total
            FROM virtual_ledger_postings
            WHERE workspace_id = ?;
            """,
            (workspace_id,),
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def allocate_budget(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        scope_type: str,
        scope_id: str,
        limit_credits: int,
        period: str,
        approval_id: str,
        idempotency_key: str,
        memo: str = "Owner-approved virtual credit budget allocation",
    ) -> dict[str, Any]:
        """Allocate virtual credits from treasury_pool -> workspace_budget (human-owner only)."""
        require_strict_int(limit_credits, "limit_credits")
        if limit_credits <= 0:
            raise ValidationError("limit_credits must be a positive integer")
        self.policy.enforce(
            actor=actor,
            workspace_id=workspace_id,
            action="budget.allocate",
            approval_id=approval_id,
        )
        self.ensure_workspace_accounts(workspace_id)
        tx_id = self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="budget_allocation",
            actor=actor,
            memo=memo,
            approval_id=approval_id,
            postings=[
                LedgerPostingInput("treasury_pool", -limit_credits),
                LedgerPostingInput("workspace_budget", limit_credits),
            ],
        )
        budget_id = new_id("vbud")
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO virtual_budgets (
                    id, workspace_id, scope_type, scope_id, owner_id,
                    limit_credits, period, approval_id, non_monetary, active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?);
                """,
                (
                    budget_id,
                    workspace_id,
                    scope_type,
                    scope_id,
                    actor.actor_id,
                    limit_credits,
                    period,
                    approval_id,
                    utc_now_iso(),
                ),
            )
        return {
            "budget_id": budget_id,
            "tx_id": tx_id,
            "limit_credits": limit_credits,
            "non_monetary": True,
        }

    def escrow_bounty(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        bounty_credits: int,
        approval_id: str,
        idempotency_key: str,
    ) -> str:
        require_strict_int(bounty_credits, "bounty_credits")
        if bounty_credits <= 0:
            raise ValidationError("bounty_credits must be positive")
        self.ensure_workspace_accounts(workspace_id)
        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="bounty_escrow",
            actor=actor,
            task_id=task_id,
            approval_id=approval_id,
            memo=f"Escrow virtual bounty for task {task_id}",
            postings=[
                LedgerPostingInput("workspace_budget", -bounty_credits),
                LedgerPostingInput("task_escrow", bounty_credits),
            ],
        )

    def release_bounty(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        recipient_role_id: str,
        bounty_credits: int,
        approval_id: str,
        idempotency_key: str,
    ) -> str:
        require_strict_int(bounty_credits, "bounty_credits")
        if bounty_credits <= 0:
            raise ValidationError("bounty_credits must be positive")
        self.ensure_workspace_accounts(workspace_id, extra_agent_roles=(recipient_role_id,))
        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="bounty_release",
            actor=actor,
            task_id=task_id,
            approval_id=approval_id,
            memo=f"Release virtual bounty for accepted task {task_id} to {recipient_role_id}",
            postings=[
                LedgerPostingInput("task_escrow", -bounty_credits),
                LedgerPostingInput(f"agent:{recipient_role_id}", bounty_credits),
            ],
        )

    def release_collaboration_bounty(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        shares: dict[str, int],
        approval_id: str,
        idempotency_key: str,
    ) -> str:
        """Split an escrowed bounty across >=2 agents with exact integer conservation."""
        if len(shares) < 2:
            raise ValidationError("Collaboration split requires at least 2 distinct agent roles")
        total = 0
        postings: list[LedgerPostingInput] = []
        roles: list[str] = []
        for role_id, credits in sorted(shares.items()):
            amt = require_strict_int(credits, f"shares[{role_id}]")
            if amt <= 0:
                raise ValidationError(f"Collaboration share for '{role_id}' must be positive")
            total += amt
            roles.append(role_id)
            postings.append(LedgerPostingInput(f"agent:{role_id}", amt))
        self.ensure_workspace_accounts(workspace_id, extra_agent_roles=roles)
        postings.insert(0, LedgerPostingInput("task_escrow", -total))
        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="collaboration_split",
            actor=actor,
            task_id=task_id,
            approval_id=approval_id,
            memo=f"Release collaborative virtual bounty for task {task_id} across {roles}",
            postings=postings,
        )

    def charge_operating_cost(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        credits: int,
        idempotency_key: str,
        memo: str = "Simulated virtual operating charge",
    ) -> str:
        require_strict_int(credits, "credits")
        if credits <= 0:
            raise ValidationError("credits must be positive")
        self.ensure_workspace_accounts(workspace_id)
        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="operating_charge",
            actor=actor,
            task_id=task_id,
            memo=memo,
            postings=[
                LedgerPostingInput("workspace_budget", -credits),
                LedgerPostingInput("operating_sink", credits),
            ],
        )

    def refund_cancelled_escrow(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        task_id: str,
        bounty_credits: int,
        idempotency_key: str,
        memo: str = "Refund escrowed virtual bounty on task cancellation",
    ) -> str:
        require_strict_int(bounty_credits, "bounty_credits")
        if bounty_credits <= 0:
            raise ValidationError("bounty_credits must be positive")
        self.ensure_workspace_accounts(workspace_id)
        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="cancellation_refund",
            actor=actor,
            task_id=task_id,
            memo=memo,
            postings=[
                LedgerPostingInput("task_escrow", -bounty_credits),
                LedgerPostingInput("workspace_budget", bounty_credits),
            ],
        )

    def post_compensating_correction(
        self,
        *,
        actor: Actor,
        workspace_id: str,
        reverses_tx_id: str,
        idempotency_key: str,
        memo: str,
        custom_postings: Sequence[LedgerPostingInput] | None = None,
    ) -> str:
        """Reverse or partially correct an earlier immutable transaction via compensating entry."""
        orig = self.db.connection.execute(
            "SELECT * FROM virtual_ledger_tx WHERE id = ? AND workspace_id = ?;",
            (reverses_tx_id, workspace_id),
        ).fetchone()
        if orig is None:
            raise NotFoundError(f"Virtual ledger tx '{reverses_tx_id}' not found in workspace")

        if custom_postings is not None:
            postings = list(custom_postings)
        else:
            orig_rows = self.db.connection.execute(
                """
                SELECT a.account_code, p.amount_credits
                FROM virtual_ledger_postings p
                JOIN virtual_accounts a ON a.id = p.account_id
                WHERE p.tx_id = ?;
                """,
                (reverses_tx_id,),
            ).fetchall()
            postings = [
                LedgerPostingInput(str(r["account_code"]), -int(r["amount_credits"]))
                for r in orig_rows
            ]

        return self._post_journal(
            workspace_id=workspace_id,
            idempotency_key=idempotency_key,
            tx_type="correction",
            actor=actor,
            task_id=orig["task_id"],
            reverses_tx_id=reverses_tx_id,
            memo=memo,
            postings=postings,
        )

    def _post_journal(
        self,
        *,
        workspace_id: str,
        idempotency_key: str,
        tx_type: str,
        actor: Actor,
        memo: str,
        postings: Sequence[LedgerPostingInput],
        task_id: str | None = None,
        approval_id: str | None = None,
        reverses_tx_id: str | None = None,
    ) -> str:
        if len(postings) < 2:
            raise UnbalancedLedgerError("Double-entry transaction requires at least 2 postings")
        total = 0
        normalized_postings: list[dict[str, Any]] = []
        for p in postings:
            amt = require_strict_int(p.amount_credits, "amount_credits")
            if amt == 0:
                raise ValidationError("Posting amount_credits cannot be zero")
            total += amt
            normalized_postings.append({"account_code": p.account_code, "amount_credits": amt})
        if total != 0:
            raise UnbalancedLedgerError(f"Virtual ledger postings must sum to 0 (got {total})")

        req_hash = sha256_canonical(
            {
                "workspace_id": workspace_id,
                "tx_type": tx_type,
                "task_id": task_id,
                "reverses_tx_id": reverses_tx_id,
                "postings": normalized_postings,
            }
        )

        with self.db.transaction() as conn:
            existing = conn.execute(
                """
                SELECT id, request_hash FROM virtual_ledger_tx
                WHERE workspace_id = ? AND idempotency_key = ?;
                """,
                (workspace_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                if str(existing["request_hash"]) != req_hash:
                    raise IdempotencyConflictError(
                        f"Idempotency key '{idempotency_key}' reused with different postings"
                    )
                return str(existing["id"])

            resolved_accounts: list[tuple[str, str, int]] = []
            for p in postings:
                acct = conn.execute(
                    """
                    SELECT id, account_type FROM virtual_accounts
                    WHERE workspace_id = ? AND account_code = ?;
                    """,
                    (workspace_id, p.account_code),
                ).fetchone()
                if acct is None:
                    raise NotFoundError(
                        f"Virtual account '{p.account_code}' not found in '{workspace_id}'"
                    )
                acct_id = str(acct["id"])
                acct_type = str(acct["account_type"])
                if acct_type in _NON_OVERDRAFT_ACCOUNT_TYPES and p.amount_credits < 0:
                    cur = conn.execute(
                        """
                        SELECT COALESCE(SUM(amount_credits), 0) AS bal
                        FROM virtual_ledger_postings
                        WHERE account_id = ?;
                        """,
                        (acct_id,),
                    ).fetchone()
                    current_bal = int(cur["bal"]) if cur is not None else 0
                    if current_bal + p.amount_credits < 0:
                        raise InsufficientCreditsError(
                            f"Insufficient virtual credits in '{p.account_code}': "
                            f"have {current_bal}, need {-p.amount_credits}"
                        )
                resolved_accounts.append((acct_id, p.account_code, p.amount_credits))

            tx_id = new_id("vtx")
            ts = utc_now_iso()
            conn.execute(
                """
                INSERT INTO virtual_ledger_tx (
                    id, workspace_id, idempotency_key, request_hash, tx_type,
                    task_id, approval_id, reverses_tx_id, actor_id, memo,
                    non_monetary, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?);
                """,
                (
                    tx_id,
                    workspace_id,
                    idempotency_key,
                    req_hash,
                    tx_type,
                    task_id,
                    approval_id,
                    reverses_tx_id,
                    actor.actor_id,
                    memo,
                    ts,
                ),
            )
            for acct_id, _code, amt in resolved_accounts:
                conn.execute(
                    """
                    INSERT INTO virtual_ledger_postings (
                        id, tx_id, workspace_id, account_id, amount_credits, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (new_id("vpost"), tx_id, workspace_id, acct_id, amt, ts),
                )

        self.audit.record(
            event_type=f"ledger.virtual.{tx_type}",
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            workspace_id=workspace_id,
            task_id=task_id,
            approval_id=approval_id,
            visibility=AuditVisibility.WORKSPACE_SAFE,
            payload={
                "tx_id": tx_id,
                "non_monetary": True,
                "reverses_tx_id": reverses_tx_id,
                "postings": normalized_postings,
                "memo": memo,
            },
        )
        return tx_id
