"""Local-only authenticated Control Plane HTTP API (127.0.0.1, zero external dependencies)."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from avengers.app import AvengersPlatform
from avengers.errors import AuthorizationError, AvengersError, NotFoundError
from avengers.models import Actor, ActorType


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

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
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
            path = urlparse(self.path).path.rstrip("/") or "/"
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
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "workspace": {
                                "id": ws.id,
                                "slug": ws.slug,
                                "name": ws.name,
                                "execution_state": str(ws.execution_state),
                                "stop_reason": ws.stop_reason,
                            },
                            "task_count": len(tasks),
                            "tasks": [
                                {"id": t["id"], "title": t["title"], "state": t["state"]}
                                for t in tasks
                            ],
                            "virtual_balances": platform.vledger.get_workspace_balances(ws_id),
                            "virtual_trial_balance": platform.vledger.trial_balance(ws_id),
                            "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(
                                ws_id
                            ),
                            "audit_chain_valid": chain.valid,
                            "evaluations": platform.evaluation.list_evaluations(ws_id),
                        },
                    )
                except NotFoundError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path.rstrip("/")
            owner = self._authenticate_owner(path)
            if owner is None:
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
