"""End-to-end tests for CLI commands and local authenticated Control Plane HTTP API."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform
from avengers.cli import main as cli_main
from avengers.workflows import run_controlled_marvel_workflow


def test_cli_init_demo_status_audit_reconstruct_and_emergency_controls(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_file = str(tmp_path / "cli_test.sqlite3")

    assert cli_main(["--db", db_file, "init"]) == 0
    init_out = json.loads(capsys.readouterr().out)
    assert init_out["status"] == "initialized"
    assert len(init_out["active_contracts"]) == 4

    assert cli_main(["--db", db_file, "run-demo"]) == 0
    demo_out = json.loads(capsys.readouterr().out)
    assert demo_out["fact_check_verdict"] == "pass"
    assert demo_out["actual_cost_micros"] == 0
    assert demo_out["virtual_trial_balance"] == 0
    ws_id = demo_out["workspace_id"]
    task_id = demo_out["task_ids"]["research"]

    assert cli_main(["--db", db_file, "audit-verify"]) == 0
    verify_out = json.loads(capsys.readouterr().out)
    assert verify_out["valid"] is True

    assert cli_main(["--db", db_file, "reconstruct", "--workspace", ws_id, "--task", task_id]) == 0
    rec_out = json.loads(capsys.readouterr().out)
    assert rec_out["chain_valid"] is True
    assert "task.closed" in rec_out["event_types"]

    assert cli_main(["--db", db_file, "pause", "--workspace", ws_id, "--reason", "CLI drill"]) == 0
    assert json.loads(capsys.readouterr().out)["execution_state"] == "paused"

    assert cli_main(["--db", db_file, "stop", "--workspace", ws_id, "--reason", "Stop drill"]) == 0
    assert json.loads(capsys.readouterr().out)["execution_state"] == "stopped"

    assert cli_main(["--db", db_file, "resume", "--workspace", ws_id, "--reason", "Cleared"]) == 0
    assert json.loads(capsys.readouterr().out)["execution_state"] == "active"

    assert cli_main(["--db", db_file, "status"]) == 0
    status_out = json.loads(capsys.readouterr().out)
    assert status_out["audit_chain_valid"] is True
    assert len(status_out["workspaces"]) == 1


def test_local_http_control_plane_auth_and_kill_switch(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "http.sqlite3")
    owner = platform.bootstrap_owner()
    summary = run_controlled_marvel_workflow(platform, owner)
    ws_id = summary["workspace_id"]
    token = str(owner.owner_session_token)

    # Non-localhost bind refused
    with pytest.raises(ValueError, match="127.0.0.1"):
        create_control_plane_server(platform, host="0.0.0.0", port=0)

    server = create_control_plane_server(platform, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"

        # Unauthenticated /health works without leaking secrets
        with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["audit_chain_valid"] is True

        # Protected route rejects missing or forged X-Owner-Token with 401
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base}/api/v1/workspaces", timeout=5)
        assert exc_info.value.code == 401

        req_forged = urllib.request.Request(
            f"{base}/api/v1/workspaces", headers={"X-Owner-Token": "forged|token"}
        )
        with pytest.raises(urllib.error.HTTPError) as exc_forged:
            urllib.request.urlopen(req_forged, timeout=5)
        assert exc_forged.value.code == 401

        # Authenticated summary succeeds
        req_ok = urllib.request.Request(
            f"{base}/api/v1/workspaces/{ws_id}/summary", headers={"X-Owner-Token": token}
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        assert body["task_count"] == 3
        assert body["actual_cost_micros"] == 0
        assert body["virtual_trial_balance"] == 0

        # Owner emergency stop via HTTP API
        req_stop = urllib.request.Request(
            f"{base}/api/v1/workspaces/{ws_id}/stop",
            data=json.dumps({"reason": "HTTP kill switch test"}).encode("utf-8"),
            headers={"X-Owner-Token": token, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_stop, timeout=5) as resp:
            stopped = json.loads(resp.read().decode("utf-8"))
        assert stopped["execution_state"] == "stopped"
    finally:
        server.shutdown()
        server.server_close()
        platform.close()
