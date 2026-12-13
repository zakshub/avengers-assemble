"""Security and isolation tests for Trust Boundary TB-2 OS subprocess sandbox (Issue #22)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

from avengers.agents.sandbox import SubprocessAgentSandbox
from avengers.app import AvengersPlatform
from avengers.errors import ExecutionTimeoutError, ValidationError
from avengers.workflows import run_controlled_marvel_workflow


def test_subprocess_runs_in_separate_pid_temp_dir_without_host_secrets(
    monkeypatch: Any,
) -> None:
    """Prove child OS process cannot see host secrets, owner tokens, or host repo cwd."""
    monkeypatch.setenv("GITHUB_PROJECTS_TOKEN", "secret_host_gh_token")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-host-openai")
    monkeypatch.setenv("AVENGERS_OWNER_SECRET", "top_secret_hmac_key")

    probe_code = (
        "import json, os, sys; "
        "_ = sys.stdin.read(); "
        "print(json.dumps({"
        "'pid': os.getpid(), "
        "'cwd': os.getcwd(), "
        "'sandbox_flag': os.environ.get('AVENGERS_SANDBOX'), "
        "'role': os.environ.get('AVENGERS_ROLE'), "
        "'gh_token': os.environ.get('GITHUB_PROJECTS_TOKEN'), "
        "'openai_key': os.environ.get('OPENAI_API_KEY'), "
        "'owner_secret': os.environ.get('AVENGERS_OWNER_SECRET')"
        "}))"
    )
    sandbox = SubprocessAgentSandbox(worker_command=[sys.executable, "-c", probe_code])
    res = sandbox.run_json_worker(role_id="market_researcher", operation="probe", payload={})

    assert res["pid"] != os.getpid()
    assert res["cwd"] != os.getcwd()
    assert "avengers_sandbox_" in res["cwd"]
    assert res["sandbox_flag"] == "1"
    assert res["role"] == "market_researcher"
    assert res["gh_token"] is None
    assert res["openai_key"] is None
    assert res["owner_secret"] is None


def test_subprocess_enforces_hard_wall_clock_timeout() -> None:
    """Hung worker process is cleanly terminated on timeout."""
    hang_code = "import time; time.sleep(5)"
    sandbox = SubprocessAgentSandbox(
        timeout_seconds=0.3,
        worker_command=[sys.executable, "-c", hang_code],
    )
    with pytest.raises(ExecutionTimeoutError, match="exceeded timeout"):
        sandbox.run_json_worker(role_id="market_researcher", operation="hang", payload={})


def test_subprocess_rejects_stdout_flood_and_invalid_json() -> None:
    """Excessive stdout or malformed output fails closed."""
    flood_code = "import sys; sys.stdout.write('x' * 5000)"
    sandbox_cap = SubprocessAgentSandbox(
        max_output_bytes=1024,
        worker_command=[sys.executable, "-c", flood_code],
    )
    with pytest.raises(ValidationError, match="exceeded cap"):
        sandbox_cap.run_json_worker(role_id="market_researcher", operation="flood", payload={})

    bad_json_sandbox = SubprocessAgentSandbox(
        worker_command=[sys.executable, "-c", "print('not valid json')"]
    )
    with pytest.raises(ValidationError, match="invalid JSON"):
        bad_json_sandbox.run_json_worker(role_id="market_researcher", operation="bad", payload={})

    nonzero_sandbox = SubprocessAgentSandbox(
        worker_command=[sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"]
    )
    with pytest.raises(ValidationError, match="exited with code 3"):
        nonzero_sandbox.run_json_worker(role_id="market_researcher", operation="err", payload={})


def test_full_marvel_workflow_executes_cleanly_through_real_subprocess_sandbox(
    tmp_path: Path,
) -> None:
    """End-to-end controlled workflow succeeds across the real OS subprocess boundary."""
    platform = AvengersPlatform(tmp_path / "sandbox_e2e.sqlite3")
    try:
        assert platform.runtime.use_subprocess_sandbox is True
        owner = platform.bootstrap_owner()
        summary = run_controlled_marvel_workflow(platform, owner)
        assert summary["fact_check_verdict"] == "pass"
        assert summary["virtual_trial_balance"] == 0
        assert summary["actual_cost_micros"] == 0
        assert summary["audit_chain_valid"] is True
    finally:
        platform.close()
