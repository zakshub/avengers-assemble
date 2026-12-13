"""Unit & security tests for Issue #14 (storage, audit, control plane, policy, ledgers)."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from avengers.audit.logger import AuditLogger
from avengers.control_plane.auth import ControlPlane, OwnerSessionManager
from avengers.errors import (
    AuthorizationError,
    EmergencyStopActiveError,
    IdempotencyConflictError,
    InsufficientCreditsError,
    PolicyDeniedError,
    SpendViolationError,
    UnbalancedLedgerError,
    ValidationError,
)
from avengers.ledger.actual_cost import ActualCostLedgerService
from avengers.ledger.virtual import VirtualLedgerService
from avengers.models import (
    Actor,
    ActorType,
    ApprovalDecision,
    ExecutionMode,
    ExecutionState,
    LedgerPostingInput,
    WorkspaceMode,
    utc_now,
)
from avengers.policy.engine import FORBIDDEN_ACTIONS, PolicyEngine
from avengers.storage.database import Database


@pytest.fixture()
def core(tmp_path: Path):
    db = Database(tmp_path / "avengers.sqlite3")
    db.migrate()
    audit = AuditLogger(db)
    sessions = OwnerSessionManager(owner_id="zakshub")
    cp = ControlPlane(db, audit, sessions)
    policy = PolicyEngine(db, audit, cp)
    vledger = VirtualLedgerService(db, audit, policy)
    cost_ledger = ActualCostLedgerService(db, audit, policy)
    owner = sessions.make_owner_actor()
    ws = cp.create_workspace(
        actor=owner,
        slug="marvel-venture",
        name="Marvel Digital Venture",
        domain_profile="marvel_media",
        workspace_mode=WorkspaceMode.CONTROLLED,
    )
    yield {
        "db": db,
        "audit": audit,
        "sessions": sessions,
        "cp": cp,
        "policy": policy,
        "vledger": vledger,
        "cost_ledger": cost_ledger,
        "owner": owner,
        "ws": ws,
        "tmp_path": tmp_path,
    }
    db.close()


def test_sqlite_migrations_backup_and_audit_chain(core) -> None:
    db: Database = core["db"]
    audit: AuditLogger = core["audit"]
    assert db.schema_version() == 1
    assert db.migrate() == []  # Idempotent

    # Secret redaction in audit payload
    audit.record(
        event_type="test.secret_check",
        actor_type=ActorType.SYSTEM,
        actor_id="sys",
        workspace_id=core["ws"].id,
        payload={
            "api_key": "super-secret-val",
            "note": "leaked ghp_1234567890abcdef and Bearer AbCdEfGhIjKlMn",
        },
    )
    events = audit.list_events(workspace_id=core["ws"].id)
    last = events[-1]
    assert last["payload"]["api_key"] == "[REDACTED]"
    assert "ghp_1234567890abcdef" not in last["payload"]["note"]
    assert "AbCdEfGhIjKlMn" not in last["payload"]["note"]
    assert audit.verify_chain().valid is True

    # Hot backup snapshot preserves verified chain
    backup_file = db.backup_to(core["tmp_path"] / "backup.sqlite3")
    backup_db = Database(backup_file)
    try:
        assert AuditLogger(backup_db).verify_chain().valid is True
    finally:
        backup_db.close()


def test_immutability_triggers_block_sql_mutation(core) -> None:
    db: Database = core["db"]
    owner: Actor = core["owner"]
    ws_id: str = core["ws"].id
    cp: ControlPlane = core["cp"]
    vledger: VirtualLedgerService = core["vledger"]
    cost_ledger: ActualCostLedgerService = core["cost_ledger"]

    appr = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="budget.allocate",
        tier=1,
        scope={"credits": 500},
        rationale="Initial virtual budget",
    )
    alloc = vledger.allocate_budget(
        actor=owner,
        workspace_id=ws_id,
        scope_type="workspace",
        scope_id=ws_id,
        limit_credits=500,
        period="fixed",
        approval_id=appr.id,
        idempotency_key="alloc-1",
    )
    cost_id = cost_ledger.record_cost(
        actor=owner,
        workspace_id=ws_id,
        run_id="run_1",
        provider="local",
        model="deterministic",
        execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
        operation="audit",
        amount_micros=0,
        pricing_verified=True,
    )

    with pytest.raises(sqlite3.IntegrityError):
        db.connection.execute("UPDATE audit_events SET event_type = 'tampered' WHERE seq = 1;")
    with pytest.raises(sqlite3.IntegrityError):
        db.connection.execute("DELETE FROM audit_events WHERE seq = 1;")
    with pytest.raises(sqlite3.IntegrityError):
        db.connection.execute(
            "UPDATE virtual_ledger_tx SET memo = 'tampered' WHERE id = ?;", (alloc["tx_id"],)
        )
    with pytest.raises(sqlite3.IntegrityError):
        db.connection.execute(
            "DELETE FROM virtual_ledger_postings WHERE tx_id = ?;", (alloc["tx_id"],)
        )
    with pytest.raises(sqlite3.IntegrityError):
        db.connection.execute(
            "UPDATE actual_cost_entries SET amount_micros = 999 WHERE id = ?;", (cost_id,)
        )


def test_policy_engine_hard_denies_forbidden_and_unknown_actions(core) -> None:
    policy: PolicyEngine = core["policy"]
    ws_id: str = core["ws"].id
    agent = Actor(actor_type=ActorType.AGENT, actor_id="ag_res", role_id="market_researcher")

    for forbidden in FORBIDDEN_ACTIONS:
        dec = policy.evaluate(actor=agent, workspace_id=ws_id, action=forbidden)
        assert dec.allowed is False
        assert dec.code == "forbidden_action_hard_deny"

    unknown = policy.evaluate(actor=agent, workspace_id=ws_id, action="shell.exec")
    assert unknown.allowed is False
    assert unknown.code == "default_deny_unknown_action"

    # Cross-workspace isolation
    cross = policy.evaluate(
        actor=agent,
        workspace_id=ws_id,
        target_workspace_id="ws_other",
        action="evidence.read",
    )
    assert cross.allowed is False
    assert cross.code == "workspace_isolation_violation"


def test_approvals_expiry_revocation_tier3_and_owner_session_auth(core) -> None:
    cp: ControlPlane = core["cp"]
    policy: PolicyEngine = core["policy"]
    owner: Actor = core["owner"]
    ws_id: str = core["ws"].id
    agent = Actor(actor_type=ActorType.AGENT, actor_id="ag_1", role_id="market_researcher")

    # Non-owner cannot create approval or forge owner token
    with pytest.raises(PolicyDeniedError):
        cp.create_approval(
            actor=agent,
            workspace_id=ws_id,
            action_class="content.publish_external",
            tier=2,
            scope={},
            rationale="self approve",
        )
    forged_owner = Actor(
        actor_type=ActorType.HUMAN_OWNER,
        actor_id="zakshub",
        owner_session_token="zakshub|2099-01-01T00:00:00Z|abc|forgedsig",
    )
    with pytest.raises(AuthorizationError):
        cp.pause_workspace(actor=forged_owner, workspace_id=ws_id, reason="forged")

    # Expired approval is denied
    past = (utc_now() - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    expired = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="content.publish_external",
        tier=2,
        scope={"artifact": "brief_1"},
        rationale="expired test",
        expires_at=past,
    )
    dec_exp = policy.evaluate(
        actor=owner, workspace_id=ws_id, action="content.publish_external", approval_id=expired.id
    )
    assert dec_exp.allowed is False
    assert dec_exp.code == "approval_expired"

    # Revoked approval is denied
    live = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="content.publish_external",
        tier=2,
        scope={"artifact": "brief_1"},
        rationale="valid then revoked",
    )
    assert (
        policy.evaluate(
            actor=owner, workspace_id=ws_id, action="content.publish_external", approval_id=live.id
        ).allowed
        is True
    )
    cp.revoke_approval(actor=owner, approval_id=live.id, reason="owner revoked")
    dec_rev = policy.evaluate(
        actor=owner, workspace_id=ws_id, action="content.publish_external", approval_id=live.id
    )
    assert dec_rev.allowed is False
    assert dec_rev.code == "approval_not_active"

    # Tier 3 requires rollback_plan
    with pytest.raises(ValidationError):
        cp.create_approval(
            actor=owner,
            workspace_id=ws_id,
            action_class="deploy.production",
            tier=3,
            scope={},
            rationale="no rollback",
        )
    t3 = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="deploy.production",
        tier=3,
        scope={},
        rationale="with rollback",
        rollback_plan="Revert release tag and restore snapshot",
    )
    assert (
        policy.evaluate(
            actor=owner, workspace_id=ws_id, action="deploy.production", approval_id=t3.id
        ).allowed
        is True
    )


def test_emergency_pause_stop_preempts_all_work_without_agent_veto(core) -> None:
    cp: ControlPlane = core["cp"]
    policy: PolicyEngine = core["policy"]
    owner: Actor = core["owner"]
    ws_id: str = core["ws"].id
    agent = Actor(actor_type=ActorType.AGENT, actor_id="ag_1", role_id="market_researcher")

    stopped = cp.stop_workspace(actor=owner, workspace_id=ws_id, reason="Incident test")
    assert stopped.execution_state == ExecutionState.STOPPED

    with pytest.raises(EmergencyStopActiveError):
        policy.enforce(actor=agent, workspace_id=ws_id, action="workspace.read")

    # Agent cannot resume workspace
    with pytest.raises(PolicyDeniedError):
        cp.resume_workspace(actor=agent, workspace_id=ws_id, rationale="agent override attempt")

    # Owner resumes cleanly
    resumed = cp.resume_workspace(actor=owner, workspace_id=ws_id, rationale="Verified safe")
    assert resumed.execution_state == ExecutionState.ACTIVE


def test_virtual_and_actual_ledgers_strict_separation_and_double_entry(core) -> None:
    cp: ControlPlane = core["cp"]
    vledger: VirtualLedgerService = core["vledger"]
    cost_ledger: ActualCostLedgerService = core["cost_ledger"]
    owner: Actor = core["owner"]
    ws_id: str = core["ws"].id
    agent = Actor(actor_type=ActorType.AGENT, actor_id="ag_res", role_id="market_researcher")

    # Agents cannot allocate their own budget
    with pytest.raises(PolicyDeniedError):
        vledger.allocate_budget(
            actor=agent,
            workspace_id=ws_id,
            scope_type="role",
            scope_id="market_researcher",
            limit_credits=1000,
            period="fixed",
            approval_id="fake",
            idempotency_key="agent-self-alloc",
        )

    appr = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="budget.allocate",
        tier=1,
        scope={"credits": 300},
        rationale="Goal G1 budget",
    )
    alloc = vledger.allocate_budget(
        actor=owner,
        workspace_id=ws_id,
        scope_type="workspace",
        scope_id=ws_id,
        limit_credits=300,
        period="fixed",
        approval_id=appr.id,
        idempotency_key="alloc-g1",
    )
    # Exact idempotent replay returns same tx_id without doubling balance
    alloc_dup = vledger.allocate_budget(
        actor=owner,
        workspace_id=ws_id,
        scope_type="workspace",
        scope_id=ws_id,
        limit_credits=300,
        period="fixed",
        approval_id=appr.id,
        idempotency_key="alloc-g1",
    )
    assert alloc_dup["tx_id"] == alloc["tx_id"]
    assert vledger.get_balance(ws_id, "workspace_budget") == 300

    # Conflicting idempotency key raises
    with pytest.raises(IdempotencyConflictError):
        vledger.allocate_budget(
            actor=owner,
            workspace_id=ws_id,
            scope_type="workspace",
            scope_id=ws_id,
            limit_credits=999,
            period="fixed",
            approval_id=appr.id,
            idempotency_key="alloc-g1",
        )

    # Reject float credits
    with pytest.raises(TypeError):
        vledger.charge_operating_cost(
            actor=owner,
            workspace_id=ws_id,
            task_id=None,  # type: ignore[arg-type]
            credits=10.5,  # type: ignore[arg-type]
            idempotency_key="bad-float",
        )

    # Overdraft blocked
    with pytest.raises(InsufficientCreditsError):
        vledger.escrow_bounty(
            actor=owner,
            workspace_id=ws_id,
            task_id=None,  # type: ignore[arg-type]
            bounty_credits=500,
            approval_id=appr.id,
            idempotency_key="escrow-overdraft",
        )

    # Unbalanced direct journal blocked
    with pytest.raises(UnbalancedLedgerError):
        vledger._post_journal(
            workspace_id=ws_id,
            idempotency_key="unbal",
            tx_type="correction",
            actor=owner,
            memo="bad",
            postings=[
                LedgerPostingInput("workspace_budget", -50),
                LedgerPostingInput("operating_sink", 40),
            ],
        )

    # Escrow -> operating charge -> release -> compensating correction
    vledger.ensure_workspace_accounts(ws_id, extra_agent_roles=("market_researcher",))
    tx_escrow = vledger._post_journal(
        workspace_id=ws_id,
        idempotency_key="escrow-1",
        tx_type="bounty_escrow",
        actor=owner,
        memo="Escrow 100",
        postings=[
            LedgerPostingInput("workspace_budget", -100),
            LedgerPostingInput("task_escrow", 100),
        ],
    )
    assert tx_escrow.startswith("vtx_")
    tx_rel = vledger._post_journal(
        workspace_id=ws_id,
        idempotency_key="release-1",
        tx_type="bounty_release",
        actor=owner,
        memo="Release 100",
        postings=[
            LedgerPostingInput("task_escrow", -100),
            LedgerPostingInput("agent:market_researcher", 100),
        ],
    )
    vledger.post_compensating_correction(
        actor=owner,
        workspace_id=ws_id,
        reverses_tx_id=tx_rel,
        idempotency_key="corr-1",
        memo="Adjust over-credit by 20",
        custom_postings=[
            LedgerPostingInput("agent:market_researcher", -20),
            LedgerPostingInput("workspace_budget", 20),
        ],
    )
    assert vledger.get_balance(ws_id, "agent:market_researcher") == 80
    assert vledger.get_balance(ws_id, "workspace_budget") == 220
    assert vledger.trial_balance(ws_id) == 0

    # Actual Cost Ledger remains strictly $0.00 and blocks unapproved non-zero spend
    assert cost_ledger.total_actual_cost_micros(ws_id) == 0
    with pytest.raises(SpendViolationError):
        cost_ledger.record_cost(
            actor=owner,
            workspace_id=ws_id,
            run_id="run_paid_1",
            provider="openai",
            model="gpt-5",
            execution_mode=ExecutionMode.LIVE_PROVIDER,
            operation="completion",
            amount_micros=5_000,
            pricing_verified=False,
        )
    with pytest.raises(PolicyDeniedError):
        cost_ledger.record_cost(
            actor=owner,
            workspace_id=ws_id,
            run_id="run_paid_2",
            provider="openai",
            model="gpt-5",
            execution_mode=ExecutionMode.LIVE_PROVIDER,
            operation="completion",
            amount_micros=5_000,
            pricing_verified=True,
        )

    # With explicit Tier 2 approval and cap, exact micro-USD is recorded separately
    paid_appr = cp.create_approval(
        actor=owner,
        workspace_id=ws_id,
        action_class="model.live_paid_call",
        tier=2,
        scope={"max_cost_micros": 10_000},
        rationale="Controlled test cap",
        decision=ApprovalDecision.APPROVED,
    )
    cost_ledger.record_cost(
        actor=owner,
        workspace_id=ws_id,
        run_id="run_paid_3",
        provider="openai",
        model="gpt-5",
        execution_mode=ExecutionMode.LIVE_PROVIDER,
        operation="completion",
        amount_micros=4_500,
        pricing_verified=True,
        approval_id=paid_appr.id,
    )
    assert cost_ledger.total_actual_cost_micros(ws_id) == 4_500
    assert vledger.trial_balance(ws_id) == 0  # Virtual ledger completely untouched
