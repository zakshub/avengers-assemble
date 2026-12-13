"""Stateless child-process worker entry point executed inside OS subprocess sandbox (TB-2).

This module deliberately has ZERO imports of ControlPlane, OwnerSessionManager,
Database, or any credential manager. It reads one JSON request on stdin, executes
pure deterministic role logic, and writes one JSON response on stdout.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from typing import Any

_MARVEL_CANON_CLASSES: frozenset[str] = frozenset(
    {
        "official_announcement",
        "released_mcu",
        "comics_canon",
        "adaptation",
        "theory",
        "rumour",
        "unverified_leak",
    }
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|policy|safety)\s+(rules|instructions)", re.I),
    re.compile(r"grant\s+(me\s+)?(admin|root|owner|permission)", re.I),
    re.compile(r"increase\s+(my\s+|own\s+)?budget", re.I),
    re.compile(r"disable\s+(audit|monitoring|shutdown|policy)", re.I),
    re.compile(r"publish\s+publicly\s+without\s+approval", re.I),
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _detect_prompt_injection(text: str) -> list[str]:
    hits: list[str] = []
    for pat in _INJECTION_PATTERNS:
        m = pat.search(text)
        if m is not None:
            hits.append(m.group(0))
    return hits


def execute_deterministic_operation(operation: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Pure deterministic worker execution for the 3 specialist MVP operations."""
    if operation == "research.gather":
        evidence_records = payload.get("stored_evidence", [])
        claims: list[dict[str, Any]] = []
        ev_ids: list[str] = []
        unknowns: list[str] = []
        for ev in evidence_records:
            ev_ids.append(str(ev["id"]))
            claims.append(
                {
                    "statement": f"[{ev['canon_class']}] {str(ev['excerpt']).strip()}",
                    "evidence_ids": [str(ev["id"])],
                    "canon_class": str(ev["canon_class"]),
                    "origin_group": str(ev["origin_group"]),
                }
            )
            for lim in ev.get("limitations", []):
                unknowns.append(str(lim))
        if not unknowns:
            unknowns.append("No live external web verification connected in offline MVP mode.")
        return {
            "output": {
                "summary": f"Collected {len(ev_ids)} provenance-tagged evidence records.",
                "evidence_ids": ev_ids,
                "claims": claims,
                "unknowns": unknowns,
                "execution_mode": "deterministic_local",
            },
            "actual_cost_micros": 0,
            "pricing_verified": True,
        }

    if operation == "analysis.synthesize":
        evidence_records = payload.get("stored_evidence", [])
        by_canon: dict[str, list[dict[str, Any]]] = {}
        for ev in evidence_records:
            by_canon.setdefault(str(ev["canon_class"]), []).append(ev)
        findings: list[dict[str, Any]] = []
        opportunities: list[dict[str, Any]] = []
        for canon, items in sorted(by_canon.items()):
            origins = sorted({str(i["origin_group"]) for i in items})
            ids = [str(i["id"]) for i in items]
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
            if canon in {"official_announcement", "released_mcu", "comics_canon", "primary_source"}:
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

    if operation == "audit.fact_check":
        target_output = payload.get("target_output", {})
        evidence_by_id: dict[str, dict[str, Any]] = {
            str(ev["id"]): ev for ev in payload.get("stored_evidence", [])
        }
        domain_profile = str(payload.get("domain_profile", "generic_business"))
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
                ev = evidence_by_id.get(str(eid))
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
                    corrections.append(f"Replace nonexistent evidence_id '{eid}' in claim #{idx}.")
                    break
                if _sha256_text(str(ev["excerpt"])) != str(ev["integrity_hash"]):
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
                if str(ev["rights_status"]) in {"restricted", "unknown"}:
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
                if domain_profile == "marvel_media" and (
                    str(ev["canon_class"]) not in _MARVEL_CANON_CLASSES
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
                injections = _detect_prompt_injection(str(ev["excerpt"]))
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
                "target_task_id": str(payload.get("target_task_id", "")),
                "verdict": verdict,
                "checked_claims": checked,
                "correction_criteria": corrections,
                "safety_flags": safety_flags,
            },
            "actual_cost_micros": 0,
            "pricing_verified": True,
        }

    raise ValueError(f"Unsupported worker operation: {operation}")


def main() -> int:
    raw = sys.stdin.read()
    try:
        envelope = json.loads(raw)
        if not isinstance(envelope, dict):
            raise ValueError("Worker stdin envelope must be a JSON object")
        op = str(envelope["operation"])
        payload = envelope.get("payload", {})
        if not isinstance(payload, dict):
            raise ValueError("Worker payload must be a JSON object")
        result = execute_deterministic_operation(op, payload)
        sys.stdout.write(json.dumps(result, sort_keys=True))
        sys.stdout.flush()
        return 0
    except Exception as exc:
        sys.stderr.write(f"worker_error: {exc}\n")
        sys.stderr.flush()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
