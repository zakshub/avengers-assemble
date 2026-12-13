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
from avengers.errors import AuthorizationError, AvengersError, NotFoundError
from avengers.models import Actor, ActorType, WorkspaceMode
from avengers.workflows import run_controlled_marvel_workflow

_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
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

            if path == "/health":
                chain = platform.audit.verify_chain()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "schema_version": platform.db.schema_version(),
                        "audit_chain_valid": chain.valid,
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
            if (
                len(parts) == 5
                and parts[:3] == ["api", "v1", "workspaces"]
                and parts[4] == "summary"
            ):
                ws_id = parts[3]
                try:
                    ws = platform.control_plane.get_workspace(ws_id)
                    tasks = platform.orchestrator.list_tasks(ws_id)
                    chain = platform.audit.verify_chain()
                    evidence = platform.evidence.list_evidence(ws_id, actor=owner)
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
                            "task_count": len(tasks),
                            "tasks": [
                                {
                                    "id": t["id"],
                                    "title": t["title"],
                                    "task_type": t["task_type"],
                                    "owner_role_id": t["owner_role_id"],
                                    "reviewer_role_id": t["reviewer_role_id"],
                                    "state": t["state"],
                                    "bounty_credits": t["bounty_credits"],
                                    "attempt_count": t["attempt_count"],
                                    "max_attempts": t["max_attempts"],
                                    "revision_count": t["revision_count"],
                                }
                                for t in tasks
                            ],
                            "evidence": evidence,
                            "virtual_balances": platform.vledger.get_workspace_balances(ws_id),
                            "virtual_trial_balance": platform.vledger.trial_balance(ws_id),
                            "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(
                                ws_id
                            ),
                            "actual_cost_entries": platform.actual_costs.list_entries(ws_id),
                            "audit_chain_valid": chain.valid,
                            "audit_total_chain_events": chain.event_count,
                            "audit_events": platform.audit.list_events(
                                workspace_id=ws_id, limit=200
                            ),
                            "evaluations": platform.evaluation.list_evaluations(ws_id),
                            "competitions": platform.market.list_competitions(ws_id),
                        },
                    )
                except NotFoundError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                except AvengersError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path.rstrip("/")
            owner = self._authenticate_owner(path)
            if owner is None:
                return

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
                    self._send_json(
                        HTTPStatus.CREATED,
                        {
                            "id": ws.id,
                            "slug": ws.slug,
                            "name": ws.name,
                            "execution_state": str(ws.execution_state),
                        },
                    )
                except (AvengersError, KeyError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/api/v1/workspaces/run-demo":
                try:
                    slug = f"marvel-baseline-{secrets.token_hex(3)}"
                    result = run_controlled_marvel_workflow(platform, owner, workspace_slug=slug)
                    self._send_json(HTTPStatus.CREATED, result)
                except (AvengersError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            parts = [p for p in path.split("/") if p]
            if len(parts) == 5 and parts[:3] == ["api", "v1", "workspaces"]:
                ws_id, action = parts[3], parts[4]
                try:
                    body = self._read_json_body()
                    if action == "pause":
                        ws = platform.control_plane.pause_workspace(
                            actor=owner,
                            workspace_id=ws_id,
                            reason=str(body.get("reason", "Owner paused via HTTP control plane")),
                        )
                    elif action == "stop":
                        ws = platform.control_plane.stop_workspace(
                            actor=owner,
                            workspace_id=ws_id,
                            reason=str(body.get("reason", "Owner stopped via HTTP control plane")),
                        )
                    elif action == "resume":
                        ws = platform.control_plane.resume_workspace(
                            actor=owner,
                            workspace_id=ws_id,
                            rationale=str(
                                body.get("rationale", "Owner resumed via HTTP control plane")
                            ),
                        )
                    else:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_action"})
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "workspace_id": ws.id,
                            "execution_state": str(ws.execution_state),
                            "stop_reason": ws.stop_reason,
                        },
                    )
                except AuthorizationError as exc:
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": str(exc)})
                except NotFoundError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                except (AvengersError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    return ThreadingHTTPServer((host, port), Handler)
