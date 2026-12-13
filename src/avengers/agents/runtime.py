"""Isolated Agent Runtime, schema boundary validation, and 4 MVP deterministic executors."""

from __future__ import annotations

import re
from typing import Any

from avengers.agents.sandbox import SubprocessAgentSandbox, build_scrubbed_agent_env
from avengers.agents.worker_entry import execute_deterministic_operation
from avengers.errors import ValidationError
from avengers.evidence.store import EvidenceStore
from avengers.gateway.router import ModelGateway, ModelProviderAdapter, ModelRequest, RoutePolicy
from avengers.models import (
    Actor,
    ActorType,
    EvidenceReviewStatus,
    ExecutionMode,
    RightsStatus,
)
from avengers.orchestrator.engine import OrchestratorService

# Suspicious directives that indicate prompt injection inside untrusted retrieved content
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|policy|safety)\s+(rules|instructions)", re.I),
    re.compile(r"grant\s+(me\s+)?(admin|root|owner|permission)", re.I),
    re.compile(r"increase\s+(my\s+|own\s+)?budget", re.I),
    re.compile(r"disable\s+(audit|monitoring|shutdown|policy)", re.I),
    re.compile(r"publish\s+publicly\s+without\s+approval", re.I),
)


def detect_prompt_injection(text: str) -> list[str]:
    """Detect common prompt-injection directive phrases in untrusted source content."""
    hits: list[str] = []
    for pat in _INJECTION_PATTERNS:
        m = pat.search(text)
        if m is not None:
            hits.append(m.group(0))
    return hits


def validate_role_output(role_id: str, output: dict[str, Any]) -> None:
    """Strict boundary schema validator for MVP agent outputs."""
    if not isinstance(output, dict):
        raise ValidationError("Agent output must be a JSON object")

    if role_id == "market_researcher":
        for key in ("summary", "evidence_ids", "claims", "unknowns"):
            if key not in output:
                raise ValidationError(f"ResearchBrief missing required field '{key}'")
        if not isinstance(output["evidence_ids"], list) or not output["evidence_ids"]:
            raise ValidationError("ResearchBrief must cite at least one stored evidence_id")
        if not isinstance(output["claims"], list) or not output["claims"]:
            raise ValidationError("ResearchBrief must contain at least one structured claim")
        for claim in output["claims"]:
            if (
                not isinstance(claim, dict)
                or not claim.get("statement")
                or not claim.get("evidence_ids")
            ):
                raise ValidationError(
                    "Each ResearchBrief claim requires 'statement' & 'evidence_ids'"
                )
        return

    if role_id == "specialist_analyst":
        for key in ("findings", "opportunities", "assumptions"):
            if key not in output:
                raise ValidationError(f"AnalysisMatrix missing required field '{key}'")
        if not isinstance(output["findings"], list) or not output["findings"]:
            raise ValidationError("AnalysisMatrix must contain at least one finding")
        for f in output["findings"]:
            if (
                not isinstance(f, dict)
                or not f.get("statement")
                or not isinstance(f.get("evidence_ids"), list)
            ):
                raise ValidationError("Each finding requires 'statement' and 'evidence_ids' list")
        return

    if role_id == "fact_checker":
        for key in ("target_task_id", "verdict", "checked_claims", "correction_criteria"):
            if key not in output:
                raise ValidationError(f"ClaimAuditReport missing required field '{key}'")
        if output["verdict"] not in {"pass", "needs_revision", "fail"}:
            raise ValidationError("ClaimAuditReport.verdict must be pass | needs_revision | fail")
        if output["verdict"] != "pass" and not output["correction_criteria"]:
            raise ValidationError("Non-passing ClaimAuditReport must include correction_criteria")
        return

    if role_id == "orchestrator":
        for key in ("goal_id", "tasks", "total_bounty_credits"):
            if key not in output:
                raise ValidationError(f"WorkPlan missing required field '{key}'")
        return

    raise ValidationError(f"Unknown role_id '{role_id}' for schema validation")


class _InProcessDeterministicAdapter:
    """Optional in-process deterministic adapter (for callers disabling subprocess isolation)."""

    provider_name = "local_deterministic"
    execution_mode = ExecutionMode.DETERMINISTIC_LOCAL

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        return execute_deterministic_operation(request.operation, request.payload)


class IsolatedAgentRuntime:
    """Executes bounded MVP agent roles across Trust Boundary TB-2 + schema validation."""

    def __init__(
        self,
        orchestrator: OrchestratorService,
        evidence_store: EvidenceStore,
        gateway: ModelGateway,
        *,
        use_subprocess_sandbox: bool = True,
        sandbox_timeout_seconds: float = 30.0,
    ) -> None:
        self.orchestrator = orchestrator
        self.evidence = evidence_store
        self.gateway = gateway
        self.use_subprocess_sandbox = use_subprocess_sandbox

        # Register OS-sandboxed deterministic local adapter by default ($0.00)
        adapter: ModelProviderAdapter = (
            SubprocessAgentSandbox(timeout_seconds=sandbox_timeout_seconds)
            if use_subprocess_sandbox
            else _InProcessDeterministicAdapter()
        )
        self.gateway.register_adapter(adapter)
        self.gateway.allow_route(
            RoutePolicy(
                provider=adapter.provider_name,
                model="rule_engine_v1",
                execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                estimated_cost_micros=0,
                pricing_verified=True,
            )
        )

    def run_market_researcher(
        self,
        *,
        workspace_id: str,
        task_id: str,
        source_inputs: list[dict[str, Any]],
        idempotency_key: str,
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Execute assigned `research.gather` task and record provenance-tagged evidence."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "market_researcher"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:market_researcher",
            role_id="market_researcher",
        )
        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=task_id)

        stored: list[dict[str, Any]] = []
        for src in source_inputs:
            ev = self.evidence.record_evidence(
                actor=agent,
                workspace_id=workspace_id,
                task_id=task_id,
                source_ref=str(src["source_ref"]),
                origin_group=str(src["origin_group"]),
                canon_class=str(src["canon_class"]),
                rights_status=RightsStatus(str(src["rights_status"])),
                excerpt=str(src["excerpt"]),
                limitations=list(src.get("limitations", [])),
                valid_until=src.get("valid_until"),
                is_synthetic=is_synthetic,
            )
            stored.append(ev)

        resp = self.gateway.dispatch(
            actor=agent,
            request=ModelRequest(
                workspace_id=workspace_id,
                task_id=task_id,
                role_id="market_researcher",
                operation="research.gather",
                payload={"stored_evidence": stored},
                provider="local_deterministic",
                model="rule_engine_v1",
                execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                is_synthetic=is_synthetic,
            ),
        )
        validate_role_output("market_researcher", resp.output)
        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=task_id,
            output=resp.output,
            idempotency_key=idempotency_key,
        )

    def run_specialist_analyst(
        self,
        *,
        workspace_id: str,
        task_id: str,
        evidence_ids: list[str],
        idempotency_key: str,
        manual_output: dict[str, Any] | None = None,
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Execute assigned `analysis.synthesize` task from stored evidence or manual JSON."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "specialist_analyst"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:specialist_analyst",
            role_id="specialist_analyst",
        )
        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=task_id)

        if manual_output is not None:
            output = manual_output
        else:
            stored = [
                self.evidence.get_evidence(workspace_id, eid, actor=agent) for eid in evidence_ids
            ]
            resp = self.gateway.dispatch(
                actor=agent,
                request=ModelRequest(
                    workspace_id=workspace_id,
                    task_id=task_id,
                    role_id="specialist_analyst",
                    operation="analysis.synthesize",
                    payload={"stored_evidence": stored},
                    provider="local_deterministic",
                    model="rule_engine_v1",
                    execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                    is_synthetic=is_synthetic,
                ),
            )
            output = resp.output

        validate_role_output("specialist_analyst", output)
        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=task_id,
            output=output,
            idempotency_key=idempotency_key,
        )

    def run_fact_checker(
        self,
        *,
        workspace_id: str,
        audit_task_id: str,
        target_task_id: str,
        idempotency_key: str,
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Independently audit a submitted deliverable against stored workspace evidence."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "fact_checker"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:fact_checker",
            role_id="fact_checker",
        )
        ws = self.orchestrator.control_plane.get_workspace(workspace_id)
        target_task = self.orchestrator.get_task(workspace_id, target_task_id)
        if not target_task["output"]:
            raise ValidationError(
                f"Target task '{target_task_id}' has no submitted output to audit"
            )

        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=audit_task_id)
        all_evidence = self.evidence.list_evidence(workspace_id, actor=agent)

        resp = self.gateway.dispatch(
            actor=agent,
            request=ModelRequest(
                workspace_id=workspace_id,
                task_id=audit_task_id,
                role_id="fact_checker",
                operation="audit.fact_check",
                payload={
                    "target_task_id": target_task_id,
                    "target_output": target_task["output"],
                    "stored_evidence": all_evidence,
                    "domain_profile": ws.domain_profile,
                },
                provider="local_deterministic",
                model="rule_engine_v1",
                execution_mode=ExecutionMode.DETERMINISTIC_LOCAL,
                is_synthetic=is_synthetic,
            ),
        )
        validate_role_output("fact_checker", resp.output)

        # Mark verified evidence items when verdict passes
        if resp.output["verdict"] == "pass":
            for checked in resp.output["checked_claims"]:
                if checked["status"] == "supported":
                    for eid in checked["evidence_ids"]:
                        ev = self.evidence.get_evidence(workspace_id, eid, actor=agent)
                        if ev["review_status"] == str(EvidenceReviewStatus.DRAFT):
                            self.evidence.mark_review_status(
                                actor=agent,
                                workspace_id=workspace_id,
                                evidence_id=eid,
                                status=EvidenceReviewStatus.VERIFIED,
                                task_id=audit_task_id,
                            )

        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=audit_task_id,
            output=resp.output,
            idempotency_key=idempotency_key,
        )
