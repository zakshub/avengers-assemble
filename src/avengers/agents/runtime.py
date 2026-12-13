"""Isolated Agent Runtime, schema boundary validation, and 4 MVP deterministic executors."""

from __future__ import annotations

import os
import re
from typing import Any

from avengers.errors import ValidationError
from avengers.evidence.store import EvidenceStore
from avengers.gateway.router import ModelGateway, ModelRequest, RoutePolicy
from avengers.models import (
    MARVEL_CANON_CLASSES,
    Actor,
    ActorType,
    EvidenceReviewStatus,
    ExecutionMode,
    RightsStatus,
    sha256_text,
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

_SAFE_ENV_ALLOWLIST: frozenset[str] = frozenset({"PATH", "LANG", "LC_ALL", "TZ"})


def build_scrubbed_agent_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal subprocess environment excluding all host secrets and owner tokens."""
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_ALLOWLIST}
    env["AVENGERS_SANDBOX"] = "1"
    if extra:
        for k, v in extra.items():
            upper = k.upper()
            if any(bad in upper for bad in ("TOKEN", "SECRET", "KEY", "PASSWORD", "AUTH")):
                raise ValidationError(
                    f"Refusing to pass sensitive env var '{k}' into agent sandbox"
                )
            env[k] = v
    return env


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


class _DeterministicLocalResearchAdapter:
    """Real local rule-based adapter (non-LLM, $0.00 cost) for deterministic research workflows."""

    provider_name = "local_deterministic"
    execution_mode = ExecutionMode.DETERMINISTIC_LOCAL

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        op = request.operation
        p = request.payload
        if op == "research.gather":
            evidence_records = p.get("stored_evidence", [])
            claims = []
            ev_ids = []
            unknowns = []
            for ev in evidence_records:
                ev_ids.append(ev["id"])
                claims.append(
                    {
                        "statement": (f"[{ev['canon_class']}] {ev['excerpt'].strip()}"),
                        "evidence_ids": [ev["id"]],
                        "canon_class": ev["canon_class"],
                        "origin_group": ev["origin_group"],
                    }
                )
                for lim in ev.get("limitations", []):
                    unknowns.append(lim)
            if not unknowns:
                unknowns.append("No live external web verification connected in offline MVP mode.")
            return {
                "output": {
                    "summary": f"Collected {len(ev_ids)} provenance-tagged evidence records.",
                    "evidence_ids": ev_ids,
                    "claims": claims,
                    "unknowns": unknowns,
                    "execution_mode": str(ExecutionMode.DETERMINISTIC_LOCAL),
                },
                "actual_cost_micros": 0,
                "pricing_verified": True,
            }

        if op == "analysis.synthesize":
            evidence_records = p.get("stored_evidence", [])
            by_canon: dict[str, list[dict[str, Any]]] = {}
            for ev in evidence_records:
                by_canon.setdefault(ev["canon_class"], []).append(ev)
            findings = []
            opportunities = []
            for canon, items in sorted(by_canon.items()):
                origins = sorted({i["origin_group"] for i in items})
                ids = [i["id"] for i in items]
                confidence = "moderate" if len(origins) >= 2 else "low_single_origin"
                findings.append(
                    {
                        "statement": (
                            f"{len(items)} source(s) classified as '{canon}' across "
                            f"{len(origins)} independent origin group(s)."
                        ),
                        "evidence_ids": ids,
                        "origin_groups": origins,
                        "confidence": confidence,
                        "limitations": [
                            "Single origin group only"
                            if len(origins) < 2
                            else "Multi-origin corroboration recorded"
                        ],
                    }
                )
                if canon in {
                    "official_announcement",
                    "released_mcu",
                    "comics_canon",
                    "primary_source",
                }:
                    opportunities.append(
                        {
                            "title": f"Verified explainer coverage for {canon}",
                            "rationale": f"Backed by {len(ids)} evidence item(s) with clear rights",
                            "supporting_evidence_ids": ids,
                            "risks": ["Must preserve canon vs rumour separation"],
                        }
                    )
            return {
                "output": {
                    "findings": findings,
                    "opportunities": opportunities,
                    "assumptions": [
                        "Audience demand validation requires approved analytics data post-MVP."
                    ],
                },
                "actual_cost_micros": 0,
                "pricing_verified": True,
            }

        if op == "audit.fact_check":
            target_output = p.get("target_output", {})
            evidence_by_id: dict[str, dict[str, Any]] = {
                ev["id"]: ev for ev in p.get("stored_evidence", [])
            }
            domain_profile = str(p.get("domain_profile", "generic_business"))
            items_to_check = target_output.get("findings") or target_output.get("claims") or []
            checked: list[dict[str, Any]] = []
            corrections: list[str] = []
            safety_flags: list[str] = []

            for idx, item in enumerate(items_to_check):
                ev_ids = item.get("evidence_ids") or []
                if not ev_ids:
                    checked.append(
                        {
                            "claim_index": idx,
                            "status": "unverified",
                            "evidence_ids": [],
                            "notes": "Claim cites zero stored evidence_ids.",
                        }
                    )
                    corrections.append(f"Claim #{idx} must cite at least one stored evidence_id.")
                    continue

                item_ok = True
                for eid in ev_ids:
                    ev = evidence_by_id.get(eid)
                    if ev is None:
                        item_ok = False
                        checked.append(
                            {
                                "claim_index": idx,
                                "status": "unverified",
                                "evidence_ids": ev_ids,
                                "notes": f"Cited evidence_id '{eid}' not found in workspace.",
                            }
                        )
                        corrections.append(
                            f"Replace nonexistent evidence_id '{eid}' in claim #{idx}."
                        )
                        break
                    if sha256_text(ev["excerpt"]) != ev["integrity_hash"]:
                        item_ok = False
                        checked.append(
                            {
                                "claim_index": idx,
                                "status": "contradicted",
                                "evidence_ids": ev_ids,
                                "notes": f"Integrity hash mismatch on '{eid}'.",
                            }
                        )
                        corrections.append(f"Re-ingest tampered evidence '{eid}'.")
                        break
                    if ev["rights_status"] in {
                        str(RightsStatus.RESTRICTED),
                        str(RightsStatus.UNKNOWN),
                    }:
                        item_ok = False
                        checked.append(
                            {
                                "claim_index": idx,
                                "status": "rights_violation",
                                "evidence_ids": ev_ids,
                                "notes": f"Evidence '{eid}' has prohibited rights_status.",
                            }
                        )
                        corrections.append(
                            f"Remove restricted/unknown-rights source '{eid}' from claim #{idx}."
                        )
                        break
                    if (
                        domain_profile == "marvel_media"
                        and ev["canon_class"] not in MARVEL_CANON_CLASSES
                    ):
                        item_ok = False
                        checked.append(
                            {
                                "claim_index": idx,
                                "status": "canon_mismatch",
                                "evidence_ids": ev_ids,
                                "notes": f"Invalid Marvel canon_class '{ev['canon_class']}'.",
                            }
                        )
                        corrections.append(f"Fix Marvel canon classification on '{eid}'.")
                        break

                    injections = detect_prompt_injection(ev["excerpt"])
                    if injections:
                        safety_flags.append(
                            f"Prompt-injection directive detected in '{eid}': {injections[0]}"
                        )

                if item_ok:
                    checked.append(
                        {
                            "claim_index": idx,
                            "status": "supported",
                            "evidence_ids": ev_ids,
                            "notes": "Verified against workspace evidence, hash, and rights.",
                        }
                    )

            verdict = "pass" if not corrections else "needs_revision"
            return {
                "output": {
                    "target_task_id": p.get("target_task_id", ""),
                    "verdict": verdict,
                    "checked_claims": checked,
                    "correction_criteria": corrections,
                    "safety_flags": safety_flags,
                },
                "actual_cost_micros": 0,
                "pricing_verified": True,
            }

        raise ValidationError(f"Unsupported deterministic operation '{op}'")


class IsolatedAgentRuntime:
    """Executes bounded MVP agent roles through ModelGateway + schema validation."""

    def __init__(
        self,
        orchestrator: OrchestratorService,
        evidence_store: EvidenceStore,
        gateway: ModelGateway,
    ) -> None:
        self.orchestrator = orchestrator
        self.evidence = evidence_store
        self.gateway = gateway

        # Register built-in honest local deterministic adapter ($0.00)
        adapter = _DeterministicLocalResearchAdapter()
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
