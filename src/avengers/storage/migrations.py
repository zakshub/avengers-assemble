"""Versioned SQLite schema migrations with DB-level governance and immutability invariants."""

from __future__ import annotations

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "0001_initial_foundation",
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE workspaces (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            domain_profile TEXT NOT NULL,
            workspace_mode TEXT NOT NULL CHECK (workspace_mode IN ('controlled', 'live')),
            execution_state TEXT NOT NULL DEFAULT 'active'
                CHECK (execution_state IN ('active', 'paused', 'stopped')),
            owner_id TEXT NOT NULL,
            stop_reason TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE agent_contracts (
            id TEXT PRIMARY KEY,
            role_id TEXT NOT NULL,
            version INTEGER NOT NULL CHECK (version >= 1),
            purpose TEXT NOT NULL,
            human_owner TEXT NOT NULL,
            allowed_task_types_json TEXT NOT NULL,
            allowed_tools_json TEXT NOT NULL,
            read_scopes_json TEXT NOT NULL,
            write_scopes_json TEXT NOT NULL,
            paid_spend_ceiling_micros INTEGER NOT NULL DEFAULT 0
                CHECK (paid_spend_ceiling_micros >= 0),
            max_attempts INTEGER NOT NULL DEFAULT 2 CHECK (max_attempts BETWEEN 1 AND 5),
            max_revisions INTEGER NOT NULL DEFAULT 2 CHECK (max_revisions BETWEEN 1 AND 5),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_at TEXT NOT NULL,
            UNIQUE(role_id, version)
        );

        CREATE TABLE approval_records (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            action_class TEXT NOT NULL,
            tier INTEGER NOT NULL CHECK (tier BETWEEN 0 AND 3),
            scope_json TEXT NOT NULL,
            approver_type TEXT NOT NULL CHECK (approver_type = 'human_owner'),
            approver_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected', 'revoked')),
            rationale TEXT NOT NULL,
            rollback_plan TEXT,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            revoked_at TEXT
        );

        CREATE INDEX idx_approvals_workspace_action
            ON approval_records(workspace_id, action_class, decision);

        CREATE TABLE goals (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            idempotency_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            title TEXT NOT NULL,
            objective TEXT NOT NULL,
            approved_budget_credits INTEGER NOT NULL CHECK (approved_budget_credits >= 0),
            status TEXT NOT NULL DEFAULT 'proposed'
                CHECK (status IN ('proposed', 'approved', 'in_progress', 'completed', 'cancelled')),
            approval_id TEXT REFERENCES approval_records(id),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(workspace_id, idempotency_key)
        );

        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            goal_id TEXT NOT NULL REFERENCES goals(id),
            idempotency_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            task_type TEXT NOT NULL,
            title TEXT NOT NULL,
            owner_role_id TEXT NOT NULL,
            reviewer_role_id TEXT,
            contract_version INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL CHECK (state IN (
                'proposed', 'approved', 'assigned', 'in_progress', 'submitted',
                'review', 'accepted', 'rejected', 'blocked', 'failed', 'closed', 'cancelled'
            )),
            attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            max_attempts INTEGER NOT NULL DEFAULT 2 CHECK (max_attempts BETWEEN 1 AND 5),
            revision_count INTEGER NOT NULL DEFAULT 0 CHECK (revision_count >= 0),
            max_revisions INTEGER NOT NULL DEFAULT 2 CHECK (max_revisions BETWEEN 1 AND 5),
            timeout_seconds INTEGER NOT NULL DEFAULT 300 CHECK (timeout_seconds BETWEEN 1 AND 3600),
            bounty_credits INTEGER NOT NULL DEFAULT 0 CHECK (bounty_credits >= 0),
            bounty_escrowed INTEGER NOT NULL DEFAULT 0 CHECK (bounty_escrowed IN (0, 1)),
            bounty_settled INTEGER NOT NULL DEFAULT 0 CHECK (bounty_settled IN (0, 1)),
            input_json TEXT NOT NULL,
            output_json TEXT,
            acceptance_criteria_json TEXT NOT NULL,
            correction_criteria_json TEXT,
            blocker_reason TEXT,
            escalation_owner TEXT,
            failure_reason TEXT,
            approval_id TEXT REFERENCES approval_records(id),
            version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
            started_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(workspace_id, idempotency_key),
            CHECK (reviewer_role_id IS NULL OR reviewer_role_id != owner_role_id)
        );

        CREATE INDEX idx_tasks_workspace_state ON tasks(workspace_id, state);
        CREATE INDEX idx_tasks_goal ON tasks(goal_id);

        CREATE TABLE task_dependencies (
            task_id TEXT NOT NULL REFERENCES tasks(id),
            depends_on_task_id TEXT NOT NULL REFERENCES tasks(id),
            PRIMARY KEY (task_id, depends_on_task_id),
            CHECK (task_id != depends_on_task_id)
        );

        CREATE TABLE idempotency_keys (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            operation TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            response_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, operation, idempotency_key)
        );

        -- Evidence & Provenance (3-stage lifecycle: draft -> verified -> promoted)
        CREATE TABLE evidence_items (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            task_id TEXT REFERENCES tasks(id),
            source_ref TEXT NOT NULL,
            origin_group TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            valid_until TEXT,
            canon_class TEXT NOT NULL,
            rights_status TEXT NOT NULL CHECK (rights_status IN (
                'verified_public', 'licensed', 'metadata_only', 'restricted', 'unknown'
            )),
            excerpt TEXT NOT NULL,
            integrity_hash TEXT NOT NULL,
            limitations_json TEXT NOT NULL,
            review_status TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN (
                'draft', 'verified', 'promoted', 'contradicted', 'superseded', 'retired'
            )),
            supersedes_id TEXT REFERENCES evidence_items(id),
            is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
            recorded_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_evidence_workspace ON evidence_items(workspace_id, review_status);

        CREATE TABLE workspace_memory (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            evidence_id TEXT NOT NULL REFERENCES evidence_items(id),
            summary TEXT NOT NULL,
            promoted_by TEXT NOT NULL,
            approval_id TEXT NOT NULL REFERENCES approval_records(id),
            promoted_at TEXT NOT NULL
        );

        -- Virtual Credit Ledger (Physically separated from real currency, non_monetary = 1)
        CREATE TABLE virtual_accounts (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            account_code TEXT NOT NULL,
            account_type TEXT NOT NULL CHECK (account_type IN (
                'treasury', 'budget', 'escrow', 'agent', 'sink'
            )),
            non_monetary INTEGER NOT NULL DEFAULT 1 CHECK (non_monetary = 1),
            created_at TEXT NOT NULL,
            UNIQUE(workspace_id, account_code)
        );

        CREATE TABLE virtual_budgets (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            scope_type TEXT NOT NULL CHECK (scope_type IN ('workspace', 'role', 'goal')),
            scope_id TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            limit_credits INTEGER NOT NULL CHECK (limit_credits >= 0),
            period TEXT NOT NULL CHECK (period IN ('fixed', 'monthly', 'goal')),
            approval_id TEXT NOT NULL REFERENCES approval_records(id),
            non_monetary INTEGER NOT NULL DEFAULT 1 CHECK (non_monetary = 1),
            expires_at TEXT,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_at TEXT NOT NULL
        );

        CREATE TABLE virtual_ledger_tx (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            idempotency_key TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            tx_type TEXT NOT NULL CHECK (tx_type IN (
                'budget_allocation', 'bounty_escrow', 'bounty_release',
                'collaboration_split', 'operating_charge', 'correction',
                'cancellation_refund'
            )),
            task_id TEXT REFERENCES tasks(id),
            approval_id TEXT REFERENCES approval_records(id),
            reverses_tx_id TEXT REFERENCES virtual_ledger_tx(id),
            actor_id TEXT NOT NULL,
            memo TEXT NOT NULL,
            non_monetary INTEGER NOT NULL DEFAULT 1 CHECK (non_monetary = 1),
            created_at TEXT NOT NULL,
            UNIQUE(workspace_id, idempotency_key)
        );

        CREATE TABLE virtual_ledger_postings (
            id TEXT PRIMARY KEY,
            tx_id TEXT NOT NULL REFERENCES virtual_ledger_tx(id),
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            account_id TEXT NOT NULL REFERENCES virtual_accounts(id),
            amount_credits INTEGER NOT NULL CHECK (amount_credits != 0),
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_vpostings_account ON virtual_ledger_postings(workspace_id, account_id);

        -- Actual Cost Ledger (Physically separated from virtual credits; integer micro-USD)
        CREATE TABLE actual_cost_entries (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            task_id TEXT REFERENCES tasks(id),
            run_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            execution_mode TEXT NOT NULL CHECK (execution_mode IN (
                'manual', 'deterministic_local', 'fixture_replay', 'live_provider'
            )),
            operation TEXT NOT NULL,
            input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
            output_tokens INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
            currency TEXT NOT NULL DEFAULT 'USD',
            amount_micros INTEGER NOT NULL CHECK (amount_micros >= 0),
            pricing_verified INTEGER NOT NULL CHECK (pricing_verified IN (0, 1)),
            approval_id TEXT REFERENCES approval_records(id),
            recorded_at TEXT NOT NULL
        );

        CREATE INDEX idx_actual_cost_workspace ON actual_cost_entries(workspace_id, recorded_at);

        -- Model Gateway runs & failed route tracking
        CREATE TABLE model_runs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            task_id TEXT REFERENCES tasks(id),
            role_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            execution_mode TEXT NOT NULL CHECK (execution_mode IN (
                'manual', 'deterministic_local', 'fixture_replay', 'live_provider'
            )),
            status TEXT NOT NULL CHECK (status IN (
                'succeeded', 'failed', 'denied', 'paused'
            )),
            failure_class TEXT,
            is_synthetic INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0, 1)),
            cost_micros INTEGER NOT NULL DEFAULT 0 CHECK (cost_micros >= 0),
            latency_ms INTEGER NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
            output_hash TEXT,
            created_at TEXT NOT NULL
        );

        -- Evaluation & Reputation Records (separate from virtual credits)
        CREATE TABLE evaluation_records (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            role_id TEXT NOT NULL,
            task_id TEXT REFERENCES tasks(id),
            rubric_version TEXT NOT NULL,
            sample_size INTEGER NOT NULL CHECK (sample_size >= 1),
            dimension_scores_json TEXT NOT NULL,
            composite_score INTEGER NOT NULL CHECK (composite_score BETWEEN 0 AND 100),
            safety_escalations_count INTEGER NOT NULL DEFAULT 0
                CHECK (safety_escalations_count >= 0),
            eligible_for_budget_review INTEGER NOT NULL
                CHECK (eligible_for_budget_review IN (0, 1)),
            notes TEXT NOT NULL,
            evaluated_at TEXT NOT NULL
        );

        -- Append-only hash-chained Audit Events
        CREATE TABLE audit_events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            timestamp_utc TEXT NOT NULL,
            workspace_id TEXT,
            actor_type TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            task_id TEXT,
            approval_id TEXT,
            event_type TEXT NOT NULL,
            visibility TEXT NOT NULL CHECK (visibility IN ('internal', 'workspace_safe')),
            payload_json TEXT NOT NULL,
            prev_hash TEXT NOT NULL,
            event_hash TEXT NOT NULL
        );

        CREATE INDEX idx_audit_workspace ON audit_events(workspace_id, seq);
        CREATE INDEX idx_audit_task ON audit_events(task_id, seq);

        -- Immutability triggers (append-only enforcement at DB layer)
        CREATE TRIGGER no_update_virtual_ledger_tx
        BEFORE UPDATE ON virtual_ledger_tx
        BEGIN
            SELECT RAISE(ABORT, 'virtual_ledger_tx is append-only; use compensating correction');
        END;

        CREATE TRIGGER no_delete_virtual_ledger_tx
        BEFORE DELETE ON virtual_ledger_tx
        BEGIN
            SELECT RAISE(ABORT, 'virtual_ledger_tx is append-only; rows cannot be deleted');
        END;

        CREATE TRIGGER no_update_virtual_ledger_postings
        BEFORE UPDATE ON virtual_ledger_postings
        BEGIN
            SELECT RAISE(ABORT, 'virtual_ledger_postings is append-only');
        END;

        CREATE TRIGGER no_delete_virtual_ledger_postings
        BEFORE DELETE ON virtual_ledger_postings
        BEGIN
            SELECT RAISE(ABORT, 'virtual_ledger_postings is append-only');
        END;

        CREATE TRIGGER no_update_actual_cost_entries
        BEFORE UPDATE ON actual_cost_entries
        BEGIN
            SELECT RAISE(ABORT, 'actual_cost_entries is append-only');
        END;

        CREATE TRIGGER no_delete_actual_cost_entries
        BEFORE DELETE ON actual_cost_entries
        BEGIN
            SELECT RAISE(ABORT, 'actual_cost_entries is append-only');
        END;

        CREATE TRIGGER no_update_audit_events
        BEFORE UPDATE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit_events is immutable and append-only');
        END;

        CREATE TRIGGER no_delete_audit_events
        BEFORE DELETE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit_events is immutable and append-only');
        END;
        """,
    ),
    (
        2,
        "0002_economy_bidding_and_competitions",
        """
        CREATE TABLE task_bids (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            task_id TEXT NOT NULL REFERENCES tasks(id),
            bidder_role_id TEXT NOT NULL,
            proposed_credits INTEGER NOT NULL CHECK (proposed_credits >= 0),
            estimated_seconds INTEGER NOT NULL CHECK (estimated_seconds > 0),
            expected_quality_notes TEXT NOT NULL,
            risk_notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'submitted'
                CHECK (status IN ('submitted', 'selected', 'rejected')),
            selected_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_task_bids_task ON task_bids(workspace_id, task_id);

        CREATE TABLE competition_runs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            task_id TEXT NOT NULL REFERENCES tasks(id),
            rubric_version TEXT NOT NULL,
            candidates_json TEXT NOT NULL,
            evaluations_json TEXT NOT NULL,
            winner_candidate_id TEXT,
            judge_role_id TEXT NOT NULL,
            consensus_not_proof_verified INTEGER NOT NULL DEFAULT 1
                CHECK (consensus_not_proof_verified = 1),
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_competition_runs_workspace ON competition_runs(workspace_id, task_id);
        """,
    ),
    (
        3,
        "0003_gemini_telemetry_columns",
        """
        ALTER TABLE actual_cost_entries ADD COLUMN model_version TEXT;
        ALTER TABLE actual_cost_entries
            ADD COLUMN thoughts_tokens INTEGER NOT NULL DEFAULT 0 CHECK (thoughts_tokens >= 0);
        ALTER TABLE actual_cost_entries
            ADD COLUMN total_tokens INTEGER NOT NULL DEFAULT 0 CHECK (total_tokens >= 0);
        ALTER TABLE actual_cost_entries ADD COLUMN billing_tier TEXT NOT NULL DEFAULT 'local';
        ALTER TABLE actual_cost_entries ADD COLUMN response_id TEXT;

        ALTER TABLE model_runs ADD COLUMN model_version TEXT;
        ALTER TABLE model_runs
            ADD COLUMN input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0);
        ALTER TABLE model_runs
            ADD COLUMN output_tokens INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0);
        ALTER TABLE model_runs
            ADD COLUMN thoughts_tokens INTEGER NOT NULL DEFAULT 0 CHECK (thoughts_tokens >= 0);
        ALTER TABLE model_runs
            ADD COLUMN total_tokens INTEGER NOT NULL DEFAULT 0 CHECK (total_tokens >= 0);
        ALTER TABLE model_runs ADD COLUMN billing_tier TEXT NOT NULL DEFAULT 'local';
        ALTER TABLE model_runs ADD COLUMN response_id TEXT;
        """,
    ),
]
