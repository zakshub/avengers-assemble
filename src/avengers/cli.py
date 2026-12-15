"""Command-line interface for Avengers Assemble governed workforce."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform
from avengers.audit.logger import redact_secrets
from avengers.evaluation.benchmark import run_multi_workspace_evaluation
from avengers.workflows import run_controlled_marvel_workflow, run_gemini_workforce_workflow


def _emit(data: dict[str, Any]) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="avengers",
        description="Avengers Assemble — Governed Autonomous Workforce CLI ($0.00 default)",
    )
    parser.add_argument(
        "--db",
        default="data/avengers.sqlite3",
        help="Path to SQLite WAL database (default: data/avengers.sqlite3)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize SQLite WAL store and register 4 MVP agent contracts")
    sub.add_parser("status", help="Inspect workspaces, balances, actual costs, and audit integrity")
    sub.add_parser(
        "gemini-status",
        help="Inspect exclusive Google Gemini configuration and model assignments (no secrets)",
    )
    sub.add_parser(
        "run-demo",
        help="Run a controlled synthetic/deterministic Marvel research workflow ($0.00 spend)",
    )
    gem_run = sub.add_parser(
        "run-gemini",
        help="Run all 4 MVP agents end-to-end via real Google Gemini API (Free Tier, $0.00)",
    )
    gem_run.add_argument("--slug", default="marvel-gemini-live")
    gem_run.add_argument("--domain", default="marvel_media")
    pilot_run = sub.add_parser(
        "run-seo-pilot",
        help="Run Phase 9 Marvel SEO Business Pilot across all 4 MVP agents (Gemini Free Tier)",
    )
    pilot_run.add_argument("--slug", default="marvel-seo-pilot-phase9")
    pilot_run.add_argument("--backend", default="gemini", choices=["gemini", "deterministic_local"])
    pilot_run.add_argument(
        "--report-out",
        default="",
        help="Optional Markdown file path to write the compiled Marvel SEO pilot report",
    )
    sub.add_parser(
        "eval-suite",
        help="Run N=5 multi-workspace evaluation across Marvel and B2B SaaS workspaces ($0.00)",
    )
    sub.add_parser("audit-verify", help="Verify SHA-256 hash chain across all audit_events")

    rec = sub.add_parser("reconstruct", help="Reconstruct a task timeline from audit_events")
    rec.add_argument("--workspace", required=True)
    rec.add_argument("--task", required=True)

    for ctl in ("pause", "stop", "resume"):
        p = sub.add_parser(ctl, help=f"Owner control: {ctl} a workspace")
        p.add_argument("--workspace", required=True)
        p.add_argument("--reason", required=True)

    srv = sub.add_parser("serve", help="Run local 127.0.0.1 Control Center Web UI & HTTP API")
    srv.add_argument("--port", type=int, default=8788)
    srv.add_argument(
        "--print-token",
        action="store_true",
        help="Print ephemeral X-Owner-Token to stderr for local interactive sign-in",
    )

    args = parser.parse_args(argv)
    platform = AvengersPlatform(Path(args.db))
    try:
        owner = platform.bootstrap_owner()
        if args.command == "init":
            _emit(
                {
                    "status": "initialized",
                    "db_path": str(args.db),
                    "schema_version": platform.db.schema_version(),
                    "active_contracts": [
                        f"{c.role_id}@v{c.version}"
                        for c in platform.contracts.list_active_contracts()
                    ],
                    "ai_provider": platform.gemini_config.public_status(),
                }
            )
            return 0

        if args.command == "gemini-status":
            _emit(platform.gemini_config.public_status())
            return 0

        if args.command == "status":
            chain = platform.audit.verify_chain()
            workspaces_out = []
            for ws in platform.control_plane.list_workspaces():
                workspaces_out.append(
                    {
                        "id": ws.id,
                        "slug": ws.slug,
                        "execution_state": str(ws.execution_state),
                        "tasks": len(platform.orchestrator.list_tasks(ws.id)),
                        "virtual_balances": platform.vledger.get_workspace_balances(ws.id),
                        "virtual_trial_balance": platform.vledger.trial_balance(ws.id),
                        "actual_cost_micros": platform.actual_costs.total_actual_cost_micros(ws.id),
                        "token_usage": platform.actual_costs.token_usage_summary(ws.id),
                    }
                )
            _emit(
                {
                    "schema_version": platform.db.schema_version(),
                    "audit_chain_valid": chain.valid,
                    "audit_event_count": chain.event_count,
                    "ai_provider": platform.gemini_config.public_status(),
                    "workspaces": workspaces_out,
                }
            )
            return 0

        if args.command == "run-demo":
            result = run_controlled_marvel_workflow(platform, owner)
            _emit(result)
            return 0

        if args.command == "run-gemini":
            try:
                result = run_gemini_workforce_workflow(
                    platform,
                    owner,
                    workspace_slug=args.slug,
                    domain_profile=args.domain,
                )
            except Exception as exc:
                _emit(
                    {
                        "status": "failed",
                        "error_type": type(exc).__name__,
                        "error": str(redact_secrets(str(exc))),
                    }
                )
                return 2
            _emit(result)
            return 0

        if args.command == "run-seo-pilot":
            from avengers.pilot import run_marvel_seo_pilot

            try:
                report_path = Path(args.report_out) if args.report_out else None
                result = run_marvel_seo_pilot(
                    platform,
                    owner,
                    workspace_slug=args.slug,
                    execution_backend=args.backend,
                    report_output_path=report_path,
                )
            except Exception as exc:
                _emit(
                    {
                        "status": "failed",
                        "error_type": type(exc).__name__,
                        "error": str(redact_secrets(str(exc))),
                    }
                )
                return 2
            _emit(result)
            return 0

        if args.command == "eval-suite":
            result = run_multi_workspace_evaluation(platform, owner)
            _emit(result)
            return 0

        if args.command == "audit-verify":
            res = platform.audit.verify_chain()
            _emit(
                {
                    "valid": res.valid,
                    "event_count": res.event_count,
                    "broken_seq": res.broken_seq,
                    "reason": res.reason,
                }
            )
            return 0 if res.valid else 2

        if args.command == "reconstruct":
            _emit(platform.audit.reconstruct_task_timeline(args.workspace, args.task))
            return 0

        if args.command == "pause":
            ws = platform.control_plane.pause_workspace(
                actor=owner, workspace_id=args.workspace, reason=args.reason
            )
            _emit({"workspace_id": ws.id, "execution_state": str(ws.execution_state)})
            return 0

        if args.command == "stop":
            ws = platform.control_plane.stop_workspace(
                actor=owner, workspace_id=args.workspace, reason=args.reason
            )
            _emit({"workspace_id": ws.id, "execution_state": str(ws.execution_state)})
            return 0

        if args.command == "resume":
            ws = platform.control_plane.resume_workspace(
                actor=owner, workspace_id=args.workspace, rationale=args.reason
            )
            _emit({"workspace_id": ws.id, "execution_state": str(ws.execution_state)})
            return 0

        if args.command == "serve":
            server = create_control_plane_server(platform, host="127.0.0.1", port=args.port)
            print(
                f"Avengers Assemble Control Center listening on http://127.0.0.1:{args.port} "
                "(owner auth required on /api/v1/*)",
                file=sys.stderr,
            )
            if args.print_token:
                print(f"Ephemeral X-Owner-Token: {owner.owner_session_token}", file=sys.stderr)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                server.server_close()
            return 0

        return 1
    finally:
        platform.close()
