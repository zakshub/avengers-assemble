"""OS Subprocess Agent Sandbox enforcing Trust Boundary TB-2 (Issue #22).

Runs untrusted or local deterministic agent workers in a separate OS child process
with a scrubbed environment (zero host secrets, zero owner session keys),
an isolated temporary working directory, hard wall-clock timeouts, and output size caps.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from avengers.errors import ExecutionTimeoutError, ValidationError
from avengers.gateway.router import ModelRequest
from avengers.models import ExecutionMode

_SAFE_ENV_ALLOWLIST: frozenset[str] = frozenset({"PATH", "LANG", "LC_ALL", "TZ"})
_SENSITIVE_ENV_TOKENS: tuple[str, ...] = ("TOKEN", "SECRET", "KEY", "PASSWORD", "AUTH", "CRED")


def build_scrubbed_agent_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal subprocess environment excluding all host secrets and owner tokens."""
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_ALLOWLIST}
    env["AVENGERS_SANDBOX"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        for k, v in extra.items():
            upper = k.upper()
            if any(bad in upper for bad in _SENSITIVE_ENV_TOKENS):
                raise ValidationError(
                    f"Refusing to pass sensitive env var '{k}' into agent sandbox"
                )
            env[k] = v
    return env


def _package_src_root() -> str:
    # .../src/avengers/agents/sandbox.py -> .../src
    return str(Path(__file__).resolve().parents[2])


class SubprocessAgentSandbox:
    """ModelProviderAdapter running deterministic workers across an OS process boundary."""

    provider_name = "local_deterministic"
    execution_mode = ExecutionMode.DETERMINISTIC_LOCAL

    def __init__(
        self,
        *,
        timeout_seconds: float = 30.0,
        max_output_bytes: int = 512_000,
        worker_command: list[str] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValidationError("timeout_seconds must be positive")
        if max_output_bytes < 1024:
            raise ValidationError("max_output_bytes must be at least 1024 bytes")
        self.timeout_seconds = float(timeout_seconds)
        self.max_output_bytes = int(max_output_bytes)
        self._worker_command = worker_command or [
            sys.executable,
            "-I",
            "-m",
            "avengers.agents.worker_entry",
        ]

    def run_json_worker(
        self,
        *,
        role_id: str,
        operation: str,
        payload: dict[str, Any],
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Execute worker subprocess in an isolated temp directory with scrubbed environment."""
        effective_timeout = (
            float(timeout_seconds) if timeout_seconds is not None else self.timeout_seconds
        )
        src_root = _package_src_root()
        # Note: -I ignores PYTHONPATH; pass src root via clean -c bootstrap when using default cmd
        if self._worker_command[:2] == [sys.executable, "-I"]:
            cmd = [
                sys.executable,
                "-I",
                "-c",
                (
                    "import sys; "
                    f"sys.path.insert(0, {src_root!r}); "
                    "from avengers.agents.worker_entry import main; "
                    "raise SystemExit(main())"
                ),
            ]
        else:
            cmd = list(self._worker_command)

        env = build_scrubbed_agent_env({"AVENGERS_ROLE": role_id})
        envelope_bytes = json.dumps(
            {"role_id": role_id, "operation": operation, "payload": payload},
            sort_keys=True,
        ).encode("utf-8")

        with tempfile.TemporaryDirectory(prefix="avengers_sandbox_") as workdir:
            try:
                proc = subprocess.run(
                    cmd,
                    input=envelope_bytes,
                    capture_output=True,
                    cwd=workdir,
                    env=env,
                    timeout=effective_timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ExecutionTimeoutError(
                    f"Sandboxed worker for '{role_id}' exceeded timeout ({effective_timeout}s)"
                ) from exc

        if proc.returncode != 0:
            stderr_preview = proc.stderr[:400].decode("utf-8", errors="replace").strip()
            raise ValidationError(
                f"Sandboxed worker exited with code {proc.returncode}: {stderr_preview}"
            )
        if len(proc.stdout) > self.max_output_bytes:
            raise ValidationError(
                f"Sandboxed worker stdout ({len(proc.stdout)} bytes) exceeded cap "
                f"({self.max_output_bytes} bytes)"
            )
        try:
            parsed = json.loads(proc.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Sandboxed worker emitted invalid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValidationError("Sandboxed worker output envelope must be a JSON object")
        return parsed

    def invoke(self, request: ModelRequest) -> dict[str, Any]:
        return self.run_json_worker(
            role_id=request.role_id,
            operation=request.operation,
            payload=request.payload,
        )
