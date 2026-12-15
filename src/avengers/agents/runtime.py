"""Isolated Agent Runtime, schema boundary validation, and 4 MVP executors (Local + Gemini)."""

from __future__ import annotations

import re
from typing import Any

from avengers.agents.sandbox import SubprocessAgentSandbox, build_scrubbed_agent_env
from avengers.agents.worker_entry import execute_deterministic_operation
from avengers.audit.logger import redact_secrets
from avengers.errors import (
    PolicyDeniedError,
    ProviderMalformedResponseError,
    ProviderQuotaExhaustedError,
    ValidationError,
)
from avengers.evidence.store import EvidenceStore
from avengers.gateway.gemini import (
    EXCLUSIVE_LIVE_PROVIDER,
    ROLE_SYSTEM_INSTRUCTIONS,
    GeminiWorkforceConfig,
)
from avengers.gateway.router import (
    ModelGateway,
    ModelProviderAdapter,
    ModelRequest,
    ModelResponse,
    RoutePolicy,
)
from avengers.models import (
    Actor,
    ActorType,
    EvidenceReviewStatus,
    ExecutionMode,
    RightsStatus,
    require_strict_int,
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
        if not isinstance(output["tasks"], list) or not output["tasks"]:
            raise ValidationError("WorkPlan.tasks must be a non-empty list")
        total = require_strict_int(output["total_bounty_credits"], "total_bounty_credits")
        if total < 0:
            raise ValidationError("WorkPlan.total_bounty_credits cannot be negative")
        for t in output["tasks"]:
            if not isinstance(t, dict):
                raise ValidationError("Each WorkPlan task must be a JSON object")
            for tkey in (
                "task_type",
                "title",
                "owner_role_id",
                "reviewer_role_id",
                "bounty_credits",
            ):
                if tkey not in t:
                    raise ValidationError(f"WorkPlan task missing required field '{tkey}'")
            if str(t["owner_role_id"]) == str(t["reviewer_role_id"]):
                raise ValidationError(
                    "WorkPlan task must preserve reviewer_role_id != owner_role_id"
                )
            bounty = require_strict_int(t["bounty_credits"], "bounty_credits")
            if bounty < 0:
                raise ValidationError("WorkPlan task bounty_credits cannot be negative")
        return

    raise ValidationError(f"Unknown role_id '{role_id}' for schema validation")


def _response_telemetry(resp: ModelResponse) -> dict[str, Any]:
    return {
        "run_id": resp.run_id,
        "provider": resp.provider,
        "model": resp.model,
        "model_version": resp.model_version or resp.model,
        "execution_mode": str(resp.execution_mode),
        "billing_tier": resp.billing_tier,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "thoughts_tokens": resp.thoughts_tokens,
        "total_tokens": resp.total_tokens,
        "actual_cost_micros": resp.actual_cost_micros,
        "latency_ms": resp.latency_ms,
        "response_id": resp.response_id,
    }


class _InProcessDeterministicAdapter:
    """Optional in-process deterministic adapter (for callers disabling subprocess isolation)."""

    provider_name = "local_deterministic"
    execution_mode = ExecutionMode.DETERMINISTIC_LOCAL

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        return execute_deterministic_operation(request.operation, request.payload)


class IsolatedAgentRuntime:
    """Executes bounded MVP agent roles across Trust Boundary TB-2 + ModelGateway."""

    def __init__(
        self,
        orchestrator: OrchestratorService,
        evidence_store: EvidenceStore,
        gateway: ModelGateway,
        *,
        use_subprocess_sandbox: bool = True,
        sandbox_timeout_seconds: float = 30.0,
        gemini_config: GeminiWorkforceConfig | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.evidence = evidence_store
        self.gateway = gateway
        self.use_subprocess_sandbox = use_subprocess_sandbox
        self.gemini_config = gemini_config or GeminiWorkforceConfig.from_env(load_dotenv=False)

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

    def _resolve_route(
        self, *, role_id: str, execution_backend: str
    ) -> tuple[str, str, ExecutionMode, str | None]:
        """Resolve provider, model ID, execution mode, and role system instruction."""
        backend = execution_backend.strip().lower()
        if backend == "deterministic_local":
            return (
                "local_deterministic",
                "rule_engine_v1",
                ExecutionMode.DETERMINISTIC_LOCAL,
                None,
            )
        if backend == EXCLUSIVE_LIVE_PROVIDER:
            model_id = self.gemini_config.model_for_role(role_id)
            sys_inst = ROLE_SYSTEM_INSTRUCTIONS[role_id]
            return (EXCLUSIVE_LIVE_PROVIDER, model_id, ExecutionMode.LIVE_PROVIDER, sys_inst)
        raise PolicyDeniedError(
            f"Unsupported execution_backend '{execution_backend}'; only 'deterministic_local' "
            "or exclusive 'gemini' are permitted.",
            action="model.provider_isolation",
            code="unsupported_backend",
        )

    def _record_task_execution_failure(
        self, *, actor: Actor, workspace_id: str, task_id: str, exc: Exception
    ) -> None:
        """Make failed provider calls visible & traceable on the task without silent fallback."""
        safe_reason = str(redact_secrets(str(exc)))[:500] or type(exc).__name__
        try:
            if isinstance(exc, ProviderQuotaExhaustedError):
                self.orchestrator.block_task(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    blocker_reason=safe_reason,
                    escalation_owner="human_owner",
                )
            else:
                self.orchestrator.fail_task(
                    actor=actor,
                    workspace_id=workspace_id,
                    task_id=task_id,
                    failure_reason=safe_reason,
                )
        except Exception:
            # Never mask the original provider error if state transition already occurred
            pass

    def run_orchestrator_plan(
        self,
        *,
        workspace_id: str,
        goal_id: str,
        title: str,
        objective: str,
        approved_budget_credits: int,
        sources: list[dict[str, Any]],
        idempotency_prefix: str,
        execution_backend: str = EXCLUSIVE_LIVE_PROVIDER,
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Run Manager / Orchestrator (`plan.decompose`) via Gemini and propose bounded DAG."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "orchestrator"})
        orch = Actor(
            actor_type=ActorType.ORCHESTRATOR,
            actor_id="agent:orchestrator",
            role_id="orchestrator",
        )
        ws = self.orchestrator.control_plane.get_workspace(workspace_id)
        # Verify workspace is active and role is permitted to propose tasks BEFORE any API call
        self.orchestrator.policy.enforce(
            actor=orch, workspace_id=workspace_id, action="task.propose"
        )
        provider, model_id, exec_mode, sys_inst = self._resolve_route(
            role_id="orchestrator", execution_backend=execution_backend
        )
        if provider != EXCLUSIVE_LIVE_PROVIDER:
            raise ValidationError(
                "run_orchestrator_plan requires execution_backend='gemini' for live model planning"
            )

        resp = self.gateway.dispatch(
            actor=orch,
            request=ModelRequest(
                workspace_id=workspace_id,
                task_id=None,
                role_id="orchestrator",
                operation="plan.decompose",
                payload={
                    "goal_id": goal_id,
                    "title": title,
                    "objective": objective,
                    "domain_profile": ws.domain_profile,
                    "approved_budget_credits": approved_budget_credits,
                    "source_count": len(sources),
                    "required_pipeline": [
                        {
                            "task_type": "research.gather",
                            "owner_role_id": "market_researcher",
                            "reviewer_role_id": "fact_checker",
                        },
                        {
                            "task_type": "analysis.synthesize",
                            "owner_role_id": "specialist_analyst",
                            "reviewer_role_id": "fact_checker",
                        },
                        {
                            "task_type": "audit.fact_check",
                            "owner_role_id": "fact_checker",
                            "reviewer_role_id": "orchestrator",
                        },
                    ],
                },
                provider=provider,
                model=model_id,
                execution_mode=exec_mode,
                is_synthetic=is_synthetic,
                system_instruction=sys_inst,
            ),
        )
        plan = dict(resp.output)
        plan["goal_id"] = goal_id
        try:
            validate_role_output("orchestrator", plan)
        except ValidationError as exc:
            raise ProviderMalformedResponseError(
                f"Gemini orchestrator plan failed schema validation: {exc}",
                provider=EXCLUSIVE_LIVE_PROVIDER,
            ) from exc

        plan_tasks = plan["tasks"]
        by_type: dict[str, dict[str, Any]] = {}
        for item in plan_tasks:
            ttype = str(item["task_type"])
            if ttype in {"research.gather", "analysis.synthesize", "audit.fact_check"}:
                by_type[ttype] = item
        missing_types = [
            t
            for t in ("research.gather", "analysis.synthesize", "audit.fact_check")
            if t not in by_type
        ]
        if missing_types:
            raise ProviderMalformedResponseError(
                f"Gemini orchestrator plan omitted required task types: {missing_types}",
                provider=EXCLUSIVE_LIVE_PROVIDER,
            )

        total_bounty = sum(
            int(by_type[t]["bounty_credits"])
            for t in ("research.gather", "analysis.synthesize", "audit.fact_check")
        )
        if total_bounty > approved_budget_credits:
            raise ProviderMalformedResponseError(
                f"Gemini orchestrator proposed bounties ({total_bounty}) exceeding approved "
                f"goal budget ({approved_budget_credits})",
                provider=EXCLUSIVE_LIVE_PROVIDER,
            )

        r_spec = by_type["research.gather"]
        a_spec = by_type["analysis.synthesize"]
        f_spec = by_type["audit.fact_check"]

        t1 = self.orchestrator.propose_task(
            actor=orch,
            workspace_id=workspace_id,
            goal_id=goal_id,
            task_type="research.gather",
            title=str(r_spec["title"]).strip() or f"Research: {title}",
            owner_role_id="market_researcher",
            reviewer_role_id="fact_checker",
            bounty_credits=int(r_spec["bounty_credits"]),
            inputs={"topic": title, "sources": sources, "planned_by_model": resp.model_version},
            acceptance_criteria=[
                str(c) for c in (r_spec.get("acceptance_criteria") or ["All claims cite evidence"])
            ],
            idempotency_key=f"{idempotency_prefix}:t1",
        )
        t2 = self.orchestrator.propose_task(
            actor=orch,
            workspace_id=workspace_id,
            goal_id=goal_id,
            task_type="analysis.synthesize",
            title=str(a_spec["title"]).strip() or f"Analyze: {title}",
            owner_role_id="specialist_analyst",
            reviewer_role_id="fact_checker",
            bounty_credits=int(a_spec["bounty_credits"]),
            inputs={"research_task_id": t1["id"], "planned_by_model": resp.model_version},
            acceptance_criteria=[
                str(c)
                for c in (a_spec.get("acceptance_criteria") or ["Every finding cites evidence"])
            ],
            idempotency_key=f"{idempotency_prefix}:t2",
            depends_on=[t1["id"]],
        )
        t3 = self.orchestrator.propose_task(
            actor=orch,
            workspace_id=workspace_id,
            goal_id=goal_id,
            task_type="audit.fact_check",
            title=str(f_spec["title"]).strip() or f"Fact-Check: {title}",
            owner_role_id="fact_checker",
            reviewer_role_id="orchestrator",
            bounty_credits=int(f_spec["bounty_credits"]),
            inputs={"target_task_id": t2["id"], "planned_by_model": resp.model_version},
            acceptance_criteria=[
                str(c) for c in (f_spec.get("acceptance_criteria") or ["Verify hashes & citations"])
            ],
            idempotency_key=f"{idempotency_prefix}:t3",
            depends_on=[t2["id"]],
        )
        return {
            "goal_id": goal_id,
            "plan": plan,
            "tasks": [t1, t2, t3],
            "model_telemetry": _response_telemetry(resp),
        }

    def run_market_researcher(
        self,
        *,
        workspace_id: str,
        task_id: str,
        source_inputs: list[dict[str, Any]],
        idempotency_key: str,
        is_synthetic: bool = False,
        execution_backend: str = "deterministic_local",
    ) -> dict[str, Any]:
        """Execute assigned `research.gather` task and record provenance-tagged evidence."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "market_researcher"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:market_researcher",
            role_id="market_researcher",
        )
        provider, model_id, exec_mode, sys_inst = self._resolve_route(
            role_id="market_researcher", execution_backend=execution_backend
        )
        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=task_id)

        try:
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
                    provider=provider,
                    model=model_id,
                    execution_mode=exec_mode,
                    is_synthetic=is_synthetic,
                    system_instruction=sys_inst,
                ),
            )
            output = dict(resp.output)
            validate_role_output("market_researcher", output)
            valid_ids = {str(e["id"]) for e in stored}
            for eid in output["evidence_ids"]:
                if str(eid) not in valid_ids:
                    raise ProviderMalformedResponseError(
                        f"ResearchBrief cited non-existent evidence_id '{eid}'",
                        provider=provider,
                    )
            for claim in output["claims"]:
                for eid in claim["evidence_ids"]:
                    if str(eid) not in valid_ids:
                        raise ProviderMalformedResponseError(
                            f"ResearchBrief claim cited non-existent evidence_id '{eid}'",
                            provider=provider,
                        )
            output["_model_telemetry"] = _response_telemetry(resp)
        except Exception as exc:
            if execution_backend == EXCLUSIVE_LIVE_PROVIDER:
                self._record_task_execution_failure(
                    actor=agent, workspace_id=workspace_id, task_id=task_id, exc=exc
                )
            raise

        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=task_id,
            output=output,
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
        execution_backend: str = "deterministic_local",
        system_instruction_override: str | None = None,
        extra_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute assigned `analysis.synthesize` task from stored evidence or manual JSON."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "specialist_analyst"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:specialist_analyst",
            role_id="specialist_analyst",
        )
        provider, model_id, exec_mode, sys_inst = self._resolve_route(
            role_id="specialist_analyst", execution_backend=execution_backend
        )
        effective_sys_inst = (
            system_instruction_override
            if (execution_backend == EXCLUSIVE_LIVE_PROVIDER and system_instruction_override)
            else sys_inst
        )
        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=task_id)

        try:
            if manual_output is not None:
                output = manual_output
            else:
                stored = [
                    self.evidence.get_evidence(workspace_id, eid, actor=agent)
                    for eid in evidence_ids
                ]
                payload: dict[str, Any] = {"stored_evidence": stored}
                if extra_context:
                    payload.update(extra_context)
                resp = self.gateway.dispatch(
                    actor=agent,
                    request=ModelRequest(
                        workspace_id=workspace_id,
                        task_id=task_id,
                        role_id="specialist_analyst",
                        operation="analysis.synthesize",
                        payload=payload,
                        provider=provider,
                        model=model_id,
                        execution_mode=exec_mode,
                        is_synthetic=is_synthetic,
                        system_instruction=effective_sys_inst,
                    ),
                )
                output = dict(resp.output)
                output["_model_telemetry"] = _response_telemetry(resp)

            validate_role_output("specialist_analyst", output)
        except Exception as exc:
            if execution_backend == EXCLUSIVE_LIVE_PROVIDER:
                self._record_task_execution_failure(
                    actor=agent, workspace_id=workspace_id, task_id=task_id, exc=exc
                )
            raise

        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=task_id,
            output=output,
            idempotency_key=idempotency_key,
        )

    def run_orchestrator_report(
        self,
        *,
        workspace_id: str,
        goal_id: str,
        topic: str,
        verified_sources: list[dict[str, Any]],
        accepted_analysis: dict[str, Any],
        fact_check_report: dict[str, Any],
        execution_backend: str = "gemini",
        is_synthetic: bool = False,
    ) -> dict[str, Any]:
        """Have the Manager / Orchestrator compile the final report for human owner review."""
        from avengers.gateway.gemini import MANAGER_REPORT_SYSTEM_INSTRUCTION

        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "orchestrator"})
        orch = Actor(
            actor_type=ActorType.ORCHESTRATOR,
            actor_id="agent:orchestrator",
            role_id="orchestrator",
        )
        provider, model_id, exec_mode, _ = self._resolve_route(
            role_id="orchestrator", execution_backend=execution_backend
        )
        if execution_backend == "deterministic_local":
            report: dict[str, Any] = {
                "report_title": f"Executive SEO Research Report: {topic}",
                "topic": topic,
                "executive_summary": (
                    f"Compiled local report for '{topic}' from {len(verified_sources)} stored "
                    f"sources with fact-check verdict '{fact_check_report.get('verdict')}'."
                ),
                "key_verified_insights": [
                    {
                        "insight": str(f.get("statement", "")),
                        "evidence_ids": list(f.get("evidence_ids", [])),
                    }
                    for f in accepted_analysis.get("findings", [])[:5]
                ],
                "competitor_takeaways": [
                    f"{c.get('publisher', 'Competitor')}: {', '.join(c.get('content_gaps', []))}"
                    for c in accepted_analysis.get("competitor_analysis", [])
                ],
                "top_seo_priorities": [
                    {
                        "rank": int(o.get("rank", idx + 1)),
                        "title": str(o.get("title", "")),
                        "why_now": str(o.get("rationale", "")),
                        "target_intent": str(o.get("search_intent", "INFORMATIONAL")),
                    }
                    for idx, o in enumerate(accepted_analysis.get("opportunities", [])[:5])
                ],
                "fact_check_outcome_summary": (
                    f"Fact Checker verdict: {fact_check_report.get('verdict')}."
                ),
                "limitations_and_risks": list(accepted_analysis.get("assumptions", [])),
                "recommended_next_steps_for_owner": [
                    "Review and approve this report before any editorial production or publishing."
                ],
                "human_approval_required": True,
                "auto_publish_blocked": True,
            }
            return {
                "goal_id": goal_id,
                "report": report,
                "model_telemetry": {
                    "provider": provider,
                    "model": model_id,
                    "model_version": model_id,
                    "execution_mode": str(exec_mode),
                    "billing_tier": "local",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "thoughts_tokens": 0,
                    "total_tokens": 0,
                    "actual_cost_micros": 0,
                    "latency_ms": 0,
                    "response_id": None,
                },
            }

        resp = self.gateway.dispatch(
            actor=orch,
            request=ModelRequest(
                workspace_id=workspace_id,
                task_id=None,
                role_id="orchestrator",
                operation="report.compile",
                payload={
                    "goal_id": goal_id,
                    "topic": topic,
                    "verified_sources": verified_sources,
                    "accepted_analysis": accepted_analysis,
                    "fact_check_report": fact_check_report,
                },
                provider=provider,
                model=model_id,
                execution_mode=exec_mode,
                is_synthetic=is_synthetic,
                system_instruction=MANAGER_REPORT_SYSTEM_INSTRUCTION,
            ),
        )
        compiled = dict(resp.output)
        for req_key in (
            "report_title",
            "executive_summary",
            "top_seo_priorities",
            "fact_check_outcome_summary",
        ):
            if req_key not in compiled:
                raise ProviderMalformedResponseError(
                    f"Orchestrator compiled report missing required field '{req_key}'",
                    provider=provider,
                )
        compiled["human_approval_required"] = True
        compiled["auto_publish_blocked"] = True
        return {
            "goal_id": goal_id,
            "report": compiled,
            "model_telemetry": _response_telemetry(resp),
        }

    def run_fact_checker(
        self,
        *,
        workspace_id: str,
        audit_task_id: str,
        target_task_id: str,
        idempotency_key: str,
        is_synthetic: bool = False,
        execution_backend: str = "deterministic_local",
    ) -> dict[str, Any]:
        """Independently audit a submitted deliverable against stored workspace evidence."""
        _ = build_scrubbed_agent_env({"AVENGERS_ROLE": "fact_checker"})
        agent = Actor(
            actor_type=ActorType.AGENT,
            actor_id="agent:fact_checker",
            role_id="fact_checker",
        )
        provider, model_id, exec_mode, sys_inst = self._resolve_route(
            role_id="fact_checker", execution_backend=execution_backend
        )
        ws = self.orchestrator.control_plane.get_workspace(workspace_id)
        target_task = self.orchestrator.get_task(workspace_id, target_task_id)
        if not target_task["output"]:
            raise ValidationError(
                f"Target task '{target_task_id}' has no submitted output to audit"
            )

        self.orchestrator.start_task(actor=agent, workspace_id=workspace_id, task_id=audit_task_id)
        try:
            all_evidence = self.evidence.list_evidence(workspace_id, actor=agent)
            base_payload: dict[str, Any] = {
                "target_task_id": target_task_id,
                "target_output": target_task["output"],
                "stored_evidence": all_evidence,
                "domain_profile": ws.domain_profile,
            }
            pre_audit: dict[str, Any] | None = None
            if execution_backend == EXCLUSIVE_LIVE_PROVIDER:
                # Provide deterministic SHA-256 hash/rights/canon pre-checks as ground truth
                pre_audit = execute_deterministic_operation("audit.fact_check", base_payload)[
                    "output"
                ]
                dispatch_payload = {**base_payload, "pre_audit_checks": pre_audit}
            else:
                dispatch_payload = base_payload

            resp = self.gateway.dispatch(
                actor=agent,
                request=ModelRequest(
                    workspace_id=workspace_id,
                    task_id=audit_task_id,
                    role_id="fact_checker",
                    operation="audit.fact_check",
                    payload=dispatch_payload,
                    provider=provider,
                    model=model_id,
                    execution_mode=exec_mode,
                    is_synthetic=is_synthetic,
                    system_instruction=sys_inst,
                ),
            )
            output = dict(resp.output)
            output["target_task_id"] = target_task_id
            validate_role_output("fact_checker", output)

            # Fail closed: an LLM cannot override deterministic hash/rights/missing-citation defects
            if (
                pre_audit is not None
                and pre_audit.get("correction_criteria")
                and output["verdict"] == "pass"
            ):
                raise ProviderMalformedResponseError(
                    "Fact-checker LLM returned 'pass' despite deterministic evidence/hash/rights "
                    "defects; failing closed.",
                    provider=provider,
                )

            output["_model_telemetry"] = _response_telemetry(resp)

            # Mark verified evidence items when verdict passes
            stored_ids = {str(e["id"]) for e in all_evidence}
            if output["verdict"] == "pass":
                for checked in output["checked_claims"]:
                    if checked.get("status") == "supported":
                        for eid in checked.get("evidence_ids") or []:
                            if str(eid) not in stored_ids:
                                continue
                            ev = self.evidence.get_evidence(workspace_id, str(eid), actor=agent)
                            if ev["review_status"] == str(EvidenceReviewStatus.DRAFT):
                                self.evidence.mark_review_status(
                                    actor=agent,
                                    workspace_id=workspace_id,
                                    evidence_id=str(eid),
                                    status=EvidenceReviewStatus.VERIFIED,
                                    task_id=audit_task_id,
                                )
        except Exception as exc:
            if execution_backend == EXCLUSIVE_LIVE_PROVIDER:
                self._record_task_execution_failure(
                    actor=agent, workspace_id=workspace_id, task_id=audit_task_id, exc=exc
                )
            raise

        return self.orchestrator.submit_task(
            actor=agent,
            workspace_id=workspace_id,
            task_id=audit_task_id,
            output=output,
            idempotency_key=idempotency_key,
        )
