"""Automated API integration tests for Issue #30: interactive Control Plane REST lifecycle."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform


def _http_json(
    url: str,
    *,
    token: str | None = None,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    headers: dict[str, str] = {}
    if token is not None:
        headers["X-Owner-Token"] = token
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_interactive_rest_lifecycle_workspace_goal_reject_accept_memory_and_competition(
    tmp_path: Path,
) -> None:
    """Exercise every new M5 endpoint end-to-end against a real SQLite WAL + OS sandbox."""
    platform = AvengersPlatform(tmp_path / "m5_api.sqlite3")
    owner = platform.bootstrap_owner()
    token = str(owner.owner_session_token)
    server = create_control_plane_server(platform, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Create workspace with initial virtual credit pool (non-monetary)
        st, ws = _http_json(
            f"{base}/api/v1/workspaces",
            token=token,
            method="POST",
            body={
                "slug": "interactive-marvel",
                "name": "Interactive Marvel Studio",
                "domain_profile": "marvel_media",
                "workspace_mode": "controlled",
                "initial_budget_credits": 300,
            },
        )
        assert st == 201
        ws_id = ws["id"]
        assert ws["allocation_tx_id"].startswith("vtx_")

        # 2. Top up virtual budget via /budgets endpoint
        st, bud = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/budgets",
            token=token,
            method="POST",
            body={"credits": 100, "rationale": "Extra research credits"},
        )
        assert st == 201
        assert bud["non_monetary"] is True

        # 3. Create Goal -> auto-proposes 3 bounded tasks (T1 -> T2 -> T3)
        st, gres = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/goals",
            token=token,
            method="POST",
            body={
                "title": "Avengers Secret Wars Rumour Check",
                "objective": "Separate official Marvel announcements from fan speculation.",
                "bounty_per_task": 50,
            },
        )
        assert st == 201
        t1_id, t2_id, t3_id = [t["id"] for t in gres["tasks"]]

        # 4. Approve all 3 tasks (escrows 150 virtual credits)
        for tid in (t1_id, t2_id, t3_id):
            st, _ = _http_json(
                f"{base}/api/v1/workspaces/{ws_id}/tasks/{tid}/approve",
                token=token,
                method="POST",
                body={},
            )
            assert st == 200

        # 5. Run T1 in OS subprocess sandbox, then accept & close
        st, r1 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t1_id}/run",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        assert r1["task"]["state"] == "submitted"
        ev_ids = r1["task"]["output"]["evidence_ids"]
        assert len(ev_ids) == 3

        # Attempting to promote DRAFT evidence before Fact Check MUST fail (HTTP 400)
        with pytest.raises(urllib.error.HTTPError) as exc_draft:
            _http_json(
                f"{base}/api/v1/workspaces/{ws_id}/evidence/{ev_ids[0]}/promote",
                token=token,
                method="POST",
                body={"summary": "Premature promotion"},
            )
        assert exc_draft.value.code == 400

        st, acc1 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t1_id}/accept",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        assert acc1["task"]["state"] == "closed"

        # 6. Run T2 -> Owner rejects with correction criteria -> re-run T2 -> accept
        st, _ = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t2_id}/run",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        st, rej2 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t2_id}/reject",
            token=token,
            method="POST",
            body={"correction_criteria": ["Explicitly separate single-origin rumours"]},
        )
        assert st == 200
        assert rej2["task"]["state"] == "rejected"

        st, rerun2 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t2_id}/run",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        assert rerun2["task"]["revision_count"] == 1
        assert rerun2["task"]["state"] == "submitted"

        st, acc2 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t2_id}/accept",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        assert acc2["task"]["state"] == "closed"

        # 7. Run T3 (Fact Checker verifies evidence) -> Accept T3 -> Promote verified evidence!
        st, r3 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t3_id}/run",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200
        assert r3["task"]["output"]["verdict"] == "pass"

        st, _ = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t3_id}/accept",
            token=token,
            method="POST",
            body={},
        )
        assert st == 200

        st, promoted = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/evidence/{ev_ids[0]}/promote",
            token=token,
            method="POST",
            body={"summary": "Verified Marvel Studios official theatrical slate"},
        )
        assert st == 201
        assert promoted["evidence_id"] == ev_ids[0]

        # 8. Run non-consensus competition preset via API
        st, comp = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/competitions",
            token=token,
            method="POST",
            body={"task_id": t2_id},
        )
        assert st == 201
        assert comp["winner_candidate_id"] == "candidate_verified_minority"
        assert comp["consensus_not_proof_verified"] is True

        # 9. Reconstruct T2 audit timeline via API
        st, tl = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{t2_id}/timeline",
            token=token,
        )
        assert st == 200
        assert tl["chain_valid"] is True
        assert "task.rejected" in tl["event_types"]
        assert "task.closed" in tl["event_types"]

        # 10. Verify summary reflects canonical memory, zero trial balance, and $0.00 actual cost
        st, summary = _http_json(f"{base}/api/v1/workspaces/{ws_id}/summary", token=token)
        assert st == 200
        assert len(summary["canonical_memory"]) == 1
        assert len(summary["competitions"]) == 1
        assert summary["virtual_trial_balance"] == 0
        assert summary["actual_cost_micros"] == 0
        assert summary["virtual_balances"]["workspace_budget"] == 250  # 400 allocated - 150 paid

        # 11. Cancel & refund flow via API
        st, g2 = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/goals",
            token=token,
            method="POST",
            body={"title": "Cancel Test Goal", "objective": "Test refund", "bounty_per_task": 25},
        )
        c_tid = g2["tasks"][0]["id"]
        _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{c_tid}/approve",
            token=token,
            method="POST",
            body={},
        )
        st, canc = _http_json(
            f"{base}/api/v1/workspaces/{ws_id}/tasks/{c_tid}/cancel",
            token=token,
            method="POST",
            body={"reason": "Deprioritized"},
        )
        assert st == 200
        assert canc["task"]["state"] == "cancelled"
        _, post_canc_summary = _http_json(f"{base}/api/v1/workspaces/{ws_id}/summary", token=token)
        assert post_canc_summary["virtual_balances"]["workspace_budget"] == 250  # Fully refunded!
        assert post_canc_summary["virtual_trial_balance"] == 0
    finally:
        server.shutdown()
        server.server_close()
        platform.close()
