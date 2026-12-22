"""Local-only authenticated Control Plane HTTP API & Web UI (127.0.0.1, zero external deps)."""

from __future__ import annotations

import json
import secrets
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from avengers.app import AvengersPlatform
from avengers.audit.logger import redact_secrets
from avengers.errors import (
    AuthorizationError,
    AvengersError,
    NotFoundError,
    ProviderError,
    ProviderQuotaExhaustedError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ValidationError,
)
from avengers.evaluation.benchmark import CONTROLLED_B2B_SOURCES
from avengers.models import Actor, ActorType, TaskState, WorkspaceMode, require_strict_int
from avengers.workflows import (
    CONTROLLED_MARVEL_SOURCES,
    LIVE_PUBLIC_MARVEL_SOURCES,
    run_controlled_marvel_workflow,
)

_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/assets/editorial-watch-order.css": (
        "editorial-watch-order.css",
        "text/css; charset=utf-8",
    ),
    "/assets/watch-order.js": ("watch-order.js", "application/javascript; charset=utf-8"),
    "/assets/data/doomsday-watch-order.v1.json": (
        "data/doomsday-watch-order.v1.json",
        "application/json; charset=utf-8",
    ),
    "/assets/editorial-cast-matrix.css": (
        "editorial-cast-matrix.css",
        "text/css; charset=utf-8",
    ),
    "/assets/cast-matrix.js": ("cast-matrix.js", "application/javascript; charset=utf-8"),
    "/assets/data/doomsday-cast-matrix.v1.json": (
        "data/doomsday-cast-matrix.v1.json",
        "application/json; charset=utf-8",
    ),
}
_CSP_HEADER = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
)


def create_control_plane_server(
    platform: AvengersPlatform,
    *,
    host: str = "127.0.0.1",
    port: int = 8788,
) -> ThreadingHTTPServer:
    """Create a local-only HTTP server requiring X-Owner-Token for all state & control routes."""
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("MVP Control Plane HTTP server must bind to 127.0.0.1/localhost only")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", _CSP_HEADER)
            self.send_header("Cache-Control", "no-store")

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(raw)

        def _send_static(self, filename: str, content_type: str) -> None:
            asset_path = _WEB_DIR / filename
            if not asset_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "static_asset_missing"})
                return
            raw = asset_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            data = self.rfile.read(min(length, 1_048_576)).decode("utf-8")
            parsed = json.loads(data)
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed

        def _authenticate_owner(self, path: str) -> Actor | None:
            token = self.headers.get("X-Owner-Token")
            if not platform.sessions.verify_token(token):
                platform.audit.record(
                    event_type="security.access.denied",
                    actor_type=ActorType.SYSTEM,
                    actor_id="http_api",
                    payload={"path": path, "reason": "invalid_or_missing_owner_token"},
                )
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"error": "unauthorized", "message": "Valid X-Owner-Token header required"},
                )
                return None
            return Actor(
                actor_type=ActorType.HUMAN_OWNER,
                actor_id=platform.sessions.owner_id,
                role_id="human_owner",
                owner_session_token=token,
            )

        def _handle_error(self, exc: Exception) -> None:
            safe_msg = str(redact_secrets(str(exc)))
            if isinstance(exc, AuthorizationError):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": safe_msg})
            elif isinstance(exc, NotFoundError):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": safe_msg})
            elif isinstance(exc, (ProviderRateLimitError, ProviderQuotaExhaustedError)):
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {
                        "error": safe_msg,
                        "provider": exc.provider,
                        "failure_class": exc.failure_class,
                    },
                )
            elif isinstance(exc, ProviderTimeoutError):
                self._send_json(
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {
                        "error": safe_msg,
                        "provider": exc.provider,
                        "failure_class": exc.failure_class,
                    },
                )
            elif isinstance(exc, ProviderUnavailableError):
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {
                        "error": safe_msg,
                        "provider": exc.provider,
                        "failure_class": exc.failure_class,
                    },
                )
            elif isinstance(exc, ProviderError):
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {
                        "error": safe_msg,
                        "provider": exc.provider,
                        "failure_class": exc.failure_class,
                    },
                )
            elif isinstance(exc, AvengersError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": safe_msg})
            else:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": safe_msg})

        def do_GET(self) -> None:
            raw_path = urlparse(self.path).path
            path = raw_path.rstrip("/") or "/"

            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self._send_security_headers()
                self.end_headers()
                return

            if path in _STATIC_ASSETS:
                fname, ctype = _STATIC_ASSETS[path]
                self._send_static(fname, ctype)
                return

            if path == "/guides/avengers-doomsday-watch-order":
                from avengers.content.watch_order import (
                    load_watch_order_dataset,
                    render_watch_order_html,
                )

                raw = render_watch_order_html(load_watch_order_dataset()).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/guides/avengers-doomsday-cast-matrix":
                from avengers.content.cast_matrix import (
                    load_cast_matrix_dataset,
                    render_cast_matrix_html,
                )

                raw = render_cast_matrix_html(load_cast_matrix_dataset()).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/health":
                chain = platform.audit.verify_chain()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "schema_version": platform.db.schema_version(),
                        "audit_chain_valid": chain.valid,
                        "ai_provider": platform.gemini_config.public_status(),
                    },
                )
                return

            owner = self._authenticate_owner(path)
            if owner is None:
                return

            if path == "/api/v1/workspaces":
                workspaces = [
                    {
                        "id": w.id,
                        "slug": w.slug,
                        "name": w.name,
                        "domain_profile": w.domain_profile,
                        "workspace_mode": str(w.workspace_mode),
                        "execution_state": str(w.execution_state),
                    }
                    for w in platform.control_plane.list_workspaces()
                ]
                self._send_json(HTTPStatus.OK, {"workspaces": workspaces})
                return

            if path == "/api/v1/contracts":
                contracts = [
                    {
                        "id": c.id,
                        "role_id": c.role_id,
                        "version": c.version,
                        "purpose": c.purpose,
                        "allowed_task_types": list(c.allowed_task_types),
                        "allowed_tools": list(c.allowed_tools),
                        "paid_spend_ceiling_micros": c.paid_spend_ceiling_micros,
                    }
                    for c in platform.contracts.list_active_contracts()
                ]
                self._send_json(HTTPStatus.OK, {"contracts": contracts})
                return

            if path == "/api/v1/audit/verify":
                res = platform.audit.verify_chain()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "valid": res.valid,
                        "event_count": res.event_count,
                        "broken_seq": res.broken_seq,
                        "reason": res.reason,
                    },
                )
                return

            parts = [p for p in path.split("/") if p]

            # GET /api/v1/workspaces/<ws_id>/summary
            if (
                len(parts) == 5
                and parts[:3] == ["api", "v1", "workspaces"]
                and parts[4] == "summary"
            ):
                ws_id = parts[3]
                try:
                    ws = platform.control_plane.get_workspace(ws_id)
                    tasks = platform.orchestrator.list_tasks(ws_id)
                    goals = platform.orchestrator.list_goals(ws_id)
                    chain = platform.audit.verify_chain()
                    evidence = platform.evidence.list_evidence(ws_id, actor=owner)
                    memory = platform.evidence.list_memory(ws_id, actor=owner)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "workspace": {
                                "id": ws.id,
                                "slug": ws.slug,
                                "name": ws.name,
                                "domain_profile": ws.domain_profile,
                                "workspace_mode": str(ws.workspace_mode),
                                "execution_state": str(ws.execution_state),
                                "stop_reason": ws.stop_reason,
                            },
                            "goals": goals,
                            "task_count": len(tasks),
                            "tasks": [
                                {
                                    "id": t["id"],
                                    "goal_id": t["goal_id"],
                                    "title": t["title"],
                                    "task_type": t["task_type"],
                                    "owner_role_id": t["owner_role_id"],
                                    "reviewer_role_id": t["reviewer_role_id"],
                                    "state": t["state"],
                                    "bounty_credits": t["bounty_credits"],
                                    "attempt_count": t["attempt_count"],
                                    "max_attempts": t["max_attempts"],
                                    "revision_count": t["revision_count"],
                                    "max_revisions": t["max_revisions"],
                                    "inputs": t["inputs"],
                                    "output": t["output"],
                                    "correction_criteria": t["correction_criteria"],
                                    "blocker_reason": t["blocker_reason"],
                                    "failure_reason": t["failure_reason"],
                                    "depends_on": platform.orchestrator.list_task_dependencies(
                                        t["id"]
                                    ),
                                }
                                for t in tasks
                            ],
                            "evidence": evidence,
                            "canonical_memory": memory,
                            "virtual_balances": platform.vledger.get_workspace_balances(ws_id),
                            "virtual_trial_balance": platform.vledger.trial_balance(ws_id),
                            "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(
                                ws_id
                            ),
                            "actual_cost_entries": platform.actual_costs.list_entries(ws_id),
                            "token_usage": platform.actual_costs.token_usage_summary(ws_id),
                            "model_runs": platform.gateway.list_runs(ws_id),
                            "ai_provider": platform.gemini_config.public_status(),
                            "audit_chain_valid": chain.valid,
                            "audit_total_chain_events": chain.event_count,
                            "audit_events": platform.audit.list_events(
                                workspace_id=ws_id, limit=200
                            ),
                            "evaluations": platform.evaluation.list_evaluations(ws_id),
                            "competitions": platform.market.list_competitions(ws_id),
                        },
                    )
                except Exception as exc:
                    self._handle_error(exc)
                return

            # GET /api/v1/workspaces/<ws_id>/tasks/<task_id>/timeline
            if (
                len(parts) == 7
                and parts[:3] == ["api", "v1", "workspaces"]
                and parts[4] == "tasks"
                and parts[6] == "timeline"
            ):
                ws_id, task_id = parts[3], parts[5]
                try:
                    _ = platform.orchestrator.get_task(ws_id, task_id)
                    timeline = platform.audit.reconstruct_task_timeline(ws_id, task_id)
                    self._send_json(HTTPStatus.OK, timeline)
                except Exception as exc:
                    self._handle_error(exc)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path.rstrip("/")
            owner = self._authenticate_owner(path)
            if owner is None:
                return

            # POST /api/v1/workspaces
            if path == "/api/v1/workspaces":
                try:
                    body = self._read_json_body()
                    ws = platform.control_plane.create_workspace(
                        actor=owner,
                        slug=str(body["slug"]),
                        name=str(body["name"]),
                        domain_profile=str(body.get("domain_profile", "generic_business")),
                        workspace_mode=WorkspaceMode(str(body.get("workspace_mode", "controlled"))),
                    )
                    initial_credits = body.get("initial_budget_credits", 0)
                    alloc_tx_id: str | None = None
                    if initial_credits:
                        credits_int = require_strict_int(initial_credits, "initial_budget_credits")
                        if credits_int > 0:
                            appr = platform.control_plane.create_approval(
                                actor=owner,
                                workspace_id=ws.id,
                                action_class="budget.allocate",
                                tier=1,
                                scope={"credits": credits_int},
                                rationale="Initial workspace virtual credit pool (non-monetary)",
                            )
                            alloc = platform.vledger.allocate_budget(
                                actor=owner,
                                workspace_id=ws.id,
                                scope_type="workspace",
                                scope_id=ws.id,
                                limit_credits=credits_int,
                                period="fixed",
                                approval_id=appr.id,
                                idempotency_key=f"init-alloc:{ws.id}:{secrets.token_hex(4)}",
                            )
                            alloc_tx_id = str(alloc["tx_id"])
                    self._send_json(
                        HTTPStatus.CREATED,
                        {
                            "id": ws.id,
                            "slug": ws.slug,
                            "name": ws.name,
                            "domain_profile": ws.domain_profile,
                            "workspace_mode": str(ws.workspace_mode),
                            "execution_state": str(ws.execution_state),
                            "allocation_tx_id": alloc_tx_id,
                        },
                    )
                except Exception as exc:
                    self._handle_error(exc)
                return

            # POST /api/v1/workspaces/run-demo
            if path == "/api/v1/workspaces/run-demo":
                try:
                    slug = f"marvel-baseline-{secrets.token_hex(3)}"
                    result = run_controlled_marvel_workflow(platform, owner, workspace_slug=slug)
                    self._send_json(HTTPStatus.CREATED, result)
                except Exception as exc:
                    self._handle_error(exc)
                return

            parts = [p for p in path.split("/") if p]

            # POST /api/v1/contracts/<role_id>/rollback
            if (
                len(parts) == 5
                and parts[:3] == ["api", "v1", "contracts"]
                and parts[4] == "rollback"
            ):
                role_id = parts[3]
                try:
                    body = self._read_json_body()
                    target_version = require_strict_int(body["target_version"], "target_version")
                    ctr = platform.contracts.rollback_contract(
                        actor=owner, role_id=role_id, target_version=target_version
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {"role_id": ctr.role_id, "version": ctr.version, "active": ctr.active},
                    )
                except Exception as exc:
                    self._handle_error(exc)
                return

            # Workspace-scoped POST routes: /api/v1/workspaces/<ws_id>/...
            if len(parts) >= 5 and parts[:3] == ["api", "v1", "workspaces"]:
                ws_id = parts[3]
                sub = parts[4]

                # Emergency controls: pause / stop / resume
                if len(parts) == 5 and sub in {"pause", "stop", "resume"}:
                    try:
                        body = self._read_json_body()
                        if sub == "pause":
                            ws = platform.control_plane.pause_workspace(
                                actor=owner,
                                workspace_id=ws_id,
                                reason=str(body.get("reason", "Owner paused via Control Center")),
                            )
                        elif sub == "stop":
                            ws = platform.control_plane.stop_workspace(
                                actor=owner,
                                workspace_id=ws_id,
                                reason=str(body.get("reason", "Owner stopped via Control Center")),
                            )
                        else:
                            ws = platform.control_plane.resume_workspace(
                                actor=owner,
                                workspace_id=ws_id,
                                rationale=str(
                                    body.get("rationale", "Owner resumed via Control Center")
                                ),
                            )
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "workspace_id": ws.id,
                                "execution_state": str(ws.execution_state),
                                "stop_reason": ws.stop_reason,
                            },
                        )
                    except Exception as exc:
                        self._handle_error(exc)
                    return

                # POST /api/v1/workspaces/<ws_id>/budgets
                if len(parts) == 5 and sub == "budgets":
                    try:
                        body = self._read_json_body()
                        credits = require_strict_int(body["credits"], "credits")
                        rationale = str(
                            body.get("rationale", "Owner virtual credit allocation (non-monetary)")
                        )
                        appr = platform.control_plane.create_approval(
                            actor=owner,
                            workspace_id=ws_id,
                            action_class="budget.allocate",
                            tier=1,
                            scope={"credits": credits},
                            rationale=rationale,
                        )
                        res = platform.vledger.allocate_budget(
                            actor=owner,
                            workspace_id=ws_id,
                            scope_type="workspace",
                            scope_id=ws_id,
                            limit_credits=credits,
                            period=str(body.get("period", "fixed")),
                            approval_id=appr.id,
                            idempotency_key=f"ui-alloc:{ws_id}:{secrets.token_hex(6)}",
                            memo=rationale,
                        )
                        self._send_json(HTTPStatus.CREATED, res)
                    except Exception as exc:
                        self._handle_error(exc)
                    return

                # POST /api/v1/workspaces/<ws_id>/goals -> creates Goal + bounded 3-task plan
                if len(parts) == 5 and sub == "goals":
                    try:
                        body = self._read_json_body()
                        ws = platform.control_plane.get_workspace(ws_id)
                        title = str(body["title"]).strip()
                        objective = str(body["objective"]).strip()
                        execution_backend = str(
                            body.get("execution_backend", "deterministic_local")
                        ).strip()
                        bounty_each = require_strict_int(
                            body.get("bounty_per_task", 50), "bounty_per_task"
                        )
                        if bounty_each < 0:
                            raise ValidationError("bounty_per_task must be non-negative")
                        total_budget = bounty_each * 3
                        sources = body.get("sources")
                        if not isinstance(sources, list) or not sources:
                            if ws.workspace_mode == WorkspaceMode.LIVE:
                                sources = LIVE_PUBLIC_MARVEL_SOURCES
                            else:
                                sources = (
                                    CONTROLLED_MARVEL_SOURCES
                                    if ws.domain_profile == "marvel_media"
                                    else CONTROLLED_B2B_SOURCES
                                )

                        goal_key = f"ui-goal:{ws_id}:{secrets.token_hex(6)}"
                        goal = platform.orchestrator.create_goal(
                            actor=owner,
                            workspace_id=ws_id,
                            title=title,
                            objective=objective,
                            approved_budget_credits=total_budget,
                            idempotency_key=goal_key,
                        )
                        if execution_backend == "gemini":
                            plan_out = platform.runtime.run_orchestrator_plan(
                                workspace_id=ws_id,
                                goal_id=goal["id"],
                                title=title,
                                objective=objective,
                                approved_budget_credits=total_budget,
                                sources=sources,
                                idempotency_prefix=goal_key,
                                execution_backend="gemini",
                                is_synthetic=ws.workspace_mode == WorkspaceMode.CONTROLLED,
                            )
                            self._send_json(
                                HTTPStatus.CREATED,
                                {
                                    "goal": goal,
                                    "tasks": plan_out["tasks"],
                                    "model_telemetry": plan_out["model_telemetry"],
                                },
                            )
                            return

                        orch = Actor(ActorType.ORCHESTRATOR, "agent:orchestrator", "orchestrator")
                        t1 = platform.orchestrator.propose_task(
                            actor=orch,
                            workspace_id=ws_id,
                            goal_id=goal["id"],
                            task_type="research.gather",
                            title=f"Research: {title}",
                            owner_role_id="market_researcher",
                            reviewer_role_id="fact_checker",
                            bounty_credits=bounty_each,
                            inputs={"topic": title, "sources": sources},
                            acceptance_criteria=[
                                "Every claim cites stored evidence_id",
                                "Rights and canon classification valid",
                            ],
                            idempotency_key=f"{goal_key}:t1",
                        )
                        t2 = platform.orchestrator.propose_task(
                            actor=orch,
                            workspace_id=ws_id,
                            goal_id=goal["id"],
                            task_type="analysis.synthesize",
                            title=f"Analyze: {title}",
                            owner_role_id="specialist_analyst",
                            reviewer_role_id="fact_checker",
                            bounty_credits=bounty_each,
                            inputs={"research_task_id": t1["id"]},
                            acceptance_criteria=["Every finding cites >=1 stored evidence_id"],
                            idempotency_key=f"{goal_key}:t2",
                            depends_on=[t1["id"]],
                        )
                        t3 = platform.orchestrator.propose_task(
                            actor=orch,
                            workspace_id=ws_id,
                            goal_id=goal["id"],
                            task_type="audit.fact_check",
                            title=f"Fact-Check: {title}",
                            owner_role_id="fact_checker",
                            reviewer_role_id="orchestrator",
                            bounty_credits=bounty_each,
                            inputs={"target_task_id": t2["id"]},
                            acceptance_criteria=["Independent audit of citations, hashes & rights"],
                            idempotency_key=f"{goal_key}:t3",
                            depends_on=[t2["id"]],
                        )
                        self._send_json(
                            HTTPStatus.CREATED,
                            {"goal": goal, "tasks": [t1, t2, t3]},
                        )
                    except Exception as exc:
                        self._handle_error(exc)
                    return

                # POST /api/v1/workspaces/<ws_id>/competitions
                if len(parts) == 5 and sub == "competitions":
                    try:
                        body = self._read_json_body()
                        task_id = str(body["task_id"])
                        _ = platform.orchestrator.get_task(ws_id, task_id)
                        fc_agent = Actor(ActorType.AGENT, "agent:fact_checker", "fact_checker")
                        candidates = body.get("candidates")
                        if not isinstance(candidates, list) or len(candidates) < 2:
                            ev_list = platform.evidence.list_evidence(ws_id, actor=owner)
                            if not ev_list:
                                raise ValidationError(
                                    "Record at least one evidence item before running competition"
                                )
                            ev_id = str(ev_list[0]["id"])
                            candidates = [
                                {
                                    "candidate_id": "candidate_consensus_a",
                                    "provider": "candidate_a",
                                    "model": "uncited-majority-1",
                                    "output": {
                                        "findings": [
                                            {
                                                "statement": "Uncited popular claim",
                                                "evidence_ids": [],
                                            }
                                        ]
                                    },
                                },
                                {
                                    "candidate_id": "candidate_consensus_b",
                                    "provider": "candidate_b",
                                    "model": "uncited-majority-2",
                                    "output": {
                                        "findings": [
                                            {
                                                "statement": "Uncited popular claim",
                                                "evidence_ids": ["ev_nonexistent"],
                                            }
                                        ]
                                    },
                                },
                                {
                                    "candidate_id": "candidate_verified_minority",
                                    "provider": "candidate_c",
                                    "model": "evidence-cited-1",
                                    "output": {
                                        "findings": [
                                            {
                                                "statement": "Verified claim grounded in evidence",
                                                "evidence_ids": [ev_id],
                                            }
                                        ]
                                    },
                                },
                            ]
                        comp = platform.market.evaluate_competition(
                            judge_actor=fc_agent,
                            workspace_id=ws_id,
                            task_id=task_id,
                            candidates=candidates,
                        )
                        self._send_json(HTTPStatus.CREATED, comp)
                    except Exception as exc:
                        self._handle_error(exc)
                    return

                # POST /api/v1/workspaces/<ws_id>/evidence/<ev_id>/promote
                if len(parts) == 7 and sub == "evidence" and parts[6] == "promote":
                    ev_id = parts[5]
                    try:
                        body = self._read_json_body()
                        summary_text = str(body.get("summary", "")).strip()
                        if not summary_text:
                            ev = platform.evidence.get_evidence(ws_id, ev_id, actor=owner)
                            summary_text = f"[{ev['canon_class']}] {ev['excerpt'][:160]}"
                        appr = platform.control_plane.create_approval(
                            actor=owner,
                            workspace_id=ws_id,
                            action_class="memory.promote_canonical",
                            tier=1,
                            scope={"evidence_id": ev_id},
                            rationale=str(
                                body.get("rationale", "Owner promotes verified evidence to memory")
                            ),
                        )
                        promoted = platform.evidence.promote_to_memory(
                            actor=owner,
                            workspace_id=ws_id,
                            evidence_id=ev_id,
                            summary=summary_text,
                            approval_id=appr.id,
                        )
                        self._send_json(HTTPStatus.CREATED, promoted)
                    except Exception as exc:
                        self._handle_error(exc)
                    return

                # POST /api/v1/workspaces/<ws_id>/tasks/<task_id>/<action>
                if len(parts) == 7 and sub == "tasks":
                    task_id, action = parts[5], parts[6]
                    try:
                        body = self._read_json_body()
                        orch = Actor(ActorType.ORCHESTRATOR, "agent:orchestrator", "orchestrator")
                        if action == "approve":
                            appr = platform.control_plane.create_approval(
                                actor=owner,
                                workspace_id=ws_id,
                                action_class="plan.approve",
                                tier=1,
                                scope={"task_id": task_id},
                                rationale=str(
                                    body.get("rationale", "Owner approved task via Control Center")
                                ),
                            )
                            task = platform.orchestrator.approve_task(
                                actor=owner,
                                workspace_id=ws_id,
                                task_id=task_id,
                                approval_id=appr.id,
                            )
                            self._send_json(HTTPStatus.OK, {"task": task})
                            return

                        if action == "run":
                            ws = platform.control_plane.get_workspace(ws_id)
                            task = platform.orchestrator.get_task(ws_id, task_id)
                            if task["state"] in {
                                str(TaskState.APPROVED),
                                str(TaskState.REJECTED),
                                str(TaskState.FAILED),
                                str(TaskState.BLOCKED),
                            }:
                                task = platform.orchestrator.assign_task(
                                    actor=orch, workspace_id=ws_id, task_id=task_id
                                )
                            execution_backend = str(
                                body.get("execution_backend", "deterministic_local")
                            ).strip()
                            is_synth = bool(
                                body.get(
                                    "is_synthetic", ws.workspace_mode == WorkspaceMode.CONTROLLED
                                )
                            )
                            idem = f"ui-run:{task_id}:{secrets.token_hex(5)}"
                            ttype = str(task["task_type"])
                            if ttype == "research.gather":
                                sources = body.get("sources") or task["inputs"].get("sources") or []
                                if not isinstance(sources, list) or not sources:
                                    raise ValidationError(
                                        "research.gather requires at least one source input"
                                    )
                                done = platform.runtime.run_market_researcher(
                                    workspace_id=ws_id,
                                    task_id=task_id,
                                    source_inputs=sources,
                                    idempotency_key=idem,
                                    is_synthetic=is_synth,
                                    execution_backend=execution_backend,
                                )
                            elif ttype == "analysis.synthesize":
                                manual_out = body.get("manual_output")
                                ev_ids = body.get("evidence_ids")
                                if not isinstance(ev_ids, list) or not ev_ids:
                                    ev_ids = [
                                        str(e["id"])
                                        for e in platform.evidence.list_evidence(ws_id, actor=owner)
                                    ]
                                if not ev_ids and manual_out is None:
                                    raise ValidationError(
                                        "No stored evidence in workspace for analysis.synthesize"
                                    )
                                done = platform.runtime.run_specialist_analyst(
                                    workspace_id=ws_id,
                                    task_id=task_id,
                                    evidence_ids=ev_ids,
                                    idempotency_key=idem,
                                    manual_output=manual_out,
                                    is_synthetic=is_synth,
                                    execution_backend=execution_backend,
                                )
                            elif ttype == "audit.fact_check":
                                target_tid = str(
                                    body.get("target_task_id")
                                    or task["inputs"].get("target_task_id", "")
                                )
                                if not target_tid:
                                    raise ValidationError(
                                        "audit.fact_check requires target_task_id"
                                    )
                                done = platform.runtime.run_fact_checker(
                                    workspace_id=ws_id,
                                    audit_task_id=task_id,
                                    target_task_id=target_tid,
                                    idempotency_key=idem,
                                    is_synthetic=is_synth,
                                    execution_backend=execution_backend,
                                )
                            else:
                                raise ValidationError(f"Unsupported task_type '{ttype}'")
                            self._send_json(HTTPStatus.OK, {"task": done})
                            return

                        if action == "accept":
                            task = platform.orchestrator.get_task(ws_id, task_id)
                            if task["state"] == str(TaskState.SUBMITTED):
                                platform.orchestrator.start_review(
                                    actor=owner, workspace_id=ws_id, task_id=task_id
                                )
                            appr = platform.control_plane.create_approval(
                                actor=owner,
                                workspace_id=ws_id,
                                action_class="task.accept_final",
                                tier=1,
                                scope={"task_id": task_id},
                                rationale=str(
                                    body.get("rationale", "Owner accepted task via Control Center")
                                ),
                            )
                            closed = platform.orchestrator.accept_and_close_task(
                                actor=owner,
                                workspace_id=ws_id,
                                task_id=task_id,
                                approval_id=appr.id,
                            )
                            self._send_json(HTTPStatus.OK, {"task": closed})
                            return

                        if action == "reject":
                            task = platform.orchestrator.get_task(ws_id, task_id)
                            if task["state"] == str(TaskState.SUBMITTED):
                                platform.orchestrator.start_review(
                                    actor=owner, workspace_id=ws_id, task_id=task_id
                                )
                            criteria = body.get("correction_criteria")
                            if not isinstance(criteria, list) or not criteria:
                                raise ValidationError(
                                    "reject requires non-empty correction_criteria list"
                                )
                            rejected = platform.orchestrator.reject_task(
                                actor=owner,
                                workspace_id=ws_id,
                                task_id=task_id,
                                correction_criteria=[str(c) for c in criteria],
                            )
                            self._send_json(HTTPStatus.OK, {"task": rejected})
                            return

                        if action == "cancel":
                            cancelled = platform.orchestrator.cancel_task(
                                actor=owner,
                                workspace_id=ws_id,
                                task_id=task_id,
                                reason=str(
                                    body.get("reason", "Owner cancelled via Control Center")
                                ),
                            )
                            self._send_json(HTTPStatus.OK, {"task": cancelled})
                            return

                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_task_action"})
                    except Exception as exc:
                        self._handle_error(exc)
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    return ThreadingHTTPServer((host, port), Handler)
