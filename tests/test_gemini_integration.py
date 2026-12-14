"""Unit & provider-isolation tests for exclusive Google Gemini API integration (Issue #35).

These offline tests verify provider exclusivity, financial safety guards, all 8 classified
failure modes, secret redaction, and the 4-agent Gemini pipeline wiring. They do NOT claim
live Gemini API verification; live tests live separately in tests/test_gemini_live.py.
"""

from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from avengers.agents.sandbox import build_scrubbed_agent_env
from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform
from avengers.errors import (
    PolicyDeniedError,
    ProviderAuthError,
    ProviderMalformedResponseError,
    ProviderNetworkError,
    ProviderQuotaExhaustedError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    SpendViolationError,
    ValidationError,
)
from avengers.gateway.gemini import (
    DEFAULT_GEMINI_ROLE_MODELS,
    ROLE_SYSTEM_INSTRUCTIONS,
    GeminiWorkforceConfig,
)
from avengers.gateway.providers import (
    AnthropicProviderAdapter,
    GeminiProviderAdapter,
    OpenAIProviderAdapter,
    OpenRouterFreeAdapter,
)
from avengers.gateway.router import ModelRequest, RoutePolicy
from avengers.models import Actor, ActorType, ExecutionMode, TaskState, WorkspaceMode
from avengers.workflows import LIVE_PUBLIC_MARVEL_SOURCES, run_gemini_workforce_workflow


def _http_error(code: int, payload: dict[str, Any] | list[Any] | str) -> urllib.error.HTTPError:
    raw = (
        json.dumps(payload).encode("utf-8")
        if isinstance(payload, (dict, list))
        else payload.encode("utf-8")
    )
    return urllib.error.HTTPError(
        url="https://generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent",
        code=code,
        msg=f"HTTP {code}",
        hdrs=Message(),
        fp=io.BytesIO(raw),
    )


def test_gemini_exclusive_provider_blocks_other_providers(tmp_path: Path, monkeypatch: Any) -> None:
    """Default AvengersPlatform must allow ONLY Google Gemini as live AI provider."""
    monkeypatch.setenv("AVENGERS_AI_PROVIDER", "openai")
    with pytest.raises(PolicyDeniedError, match="Only Google Gemini"):
        GeminiWorkforceConfig.from_env(load_dotenv=False)

    monkeypatch.setenv("AVENGERS_AI_PROVIDER", "gemini")
    platform = AvengersPlatform(tmp_path / "exclusive.sqlite3")
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(
            actor=owner, slug="excl-ws", name="Exclusive WS", workspace_mode=WorkspaceMode.LIVE
        )
        assert platform.gateway.exclusive_live_provider == "gemini"

        for blocked_adapter in (
            OpenAIProviderAdapter(),
            AnthropicProviderAdapter(),
            OpenRouterFreeAdapter(),
        ):
            with pytest.raises(PolicyDeniedError, match="blocked"):
                platform.gateway.register_adapter(blocked_adapter)

        for prov, mod in (
            ("openai", "gpt-4o-mini"),
            ("anthropic", "claude-3-5-haiku"),
            ("openrouter_free", "meta/llama:free"),
        ):
            with pytest.raises(PolicyDeniedError, match="blocked"):
                platform.gateway.allow_route(
                    RoutePolicy(prov, mod, ExecutionMode.LIVE_PROVIDER, 0, True)
                )
            with pytest.raises(PolicyDeniedError, match="blocked"):
                platform.gateway.dispatch(
                    actor=owner,
                    request=ModelRequest(
                        workspace_id=ws.id,
                        task_id=None,
                        role_id="market_researcher",
                        operation="research.gather",
                        payload={},
                        provider=prov,
                        model=mod,
                        execution_mode=ExecutionMode.LIVE_PROVIDER,
                    ),
                )

        # Ensure non-Gemini backend is blocked in IsolatedAgentRuntime as well
        with pytest.raises(PolicyDeniedError, match="Unsupported execution_backend"):
            platform.runtime.run_orchestrator_plan(
                workspace_id=ws.id,
                goal_id="goal_x",
                title="Test",
                objective="Test",
                approved_budget_credits=100,
                sources=LIVE_PUBLIC_MARVEL_SOURCES,
                idempotency_prefix="p",
                execution_backend="openai",
            )
    finally:
        platform.close()


def test_gemini_config_role_models_and_free_tier_financial_safety(monkeypatch: Any) -> None:
    """Verify Free-Tier defaults, overrides, paid-only blocking, and secret hygiene."""
    for k in (
        "AVENGERS_AI_PROVIDER",
        "AVENGERS_GEMINI_BILLING_TIER",
        "AVENGERS_ALLOW_PAID_BILLING",
        "AVENGERS_GEMINI_MODEL",
        "AVENGERS_GEMINI_MODEL_ORCHESTRATOR",
        "AVENGERS_GEMINI_MODEL_RESEARCHER",
        "AVENGERS_GEMINI_MODEL_ANALYST",
        "AVENGERS_GEMINI_MODEL_FACT_CHECKER",
        "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(k, raising=False)

    cfg = GeminiWorkforceConfig.from_env(load_dotenv=False)
    assert cfg.role_model_map() == DEFAULT_GEMINI_ROLE_MODELS
    assert cfg.billing_tier == "free_tier"
    assert cfg.paid_billing_enabled is False
    assert cfg.is_api_key_configured() is False

    # Paid-only models blocked on Free Tier ($0.00 financial safety)
    monkeypatch.setenv("AVENGERS_GEMINI_MODEL_ORCHESTRATOR", "gemini-4-carbon")
    with pytest.raises(SpendViolationError, match="NOT available on the Free Tier"):
        GeminiWorkforceConfig.from_env(load_dotenv=False)

    # Deprecated model blocked
    monkeypatch.setenv("AVENGERS_GEMINI_MODEL_ORCHESTRATOR", "gemini-2.5-flash")
    with pytest.raises(ValidationError, match="deprecated"):
        GeminiWorkforceConfig.from_env(load_dotenv=False)

    # Non-Gemini model name blocked
    monkeypatch.setenv("AVENGERS_GEMINI_MODEL_ORCHESTRATOR", "gpt-5")
    with pytest.raises(PolicyDeniedError, match="Only official Google Gemini"):
        GeminiWorkforceConfig.from_env(load_dotenv=False)

    # Paid tier blocked unless explicitly approved
    monkeypatch.delenv("AVENGERS_GEMINI_MODEL_ORCHESTRATOR")
    monkeypatch.setenv("AVENGERS_GEMINI_BILLING_TIER", "paid_tier")
    with pytest.raises(SpendViolationError, match="Paid Gemini API billing is disabled"):
        GeminiWorkforceConfig.from_env(load_dotenv=False)

    # Configurable override works for valid free-tier model; public status never leaks key
    monkeypatch.delenv("AVENGERS_GEMINI_BILLING_TIER")
    monkeypatch.setenv("AVENGERS_GEMINI_MODEL_ANALYST", "gemini-3.6-flash")
    fake_secret = "AIza" + "SyFakeSecretDoNotLeak1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    cfg2 = GeminiWorkforceConfig.from_env(load_dotenv=False)
    assert cfg2.model_for_role("specialist_analyst") == "gemini-3.6-flash"
    pub = cfg2.public_status()
    assert pub["api_key_configured"] is True
    assert fake_secret not in json.dumps(pub)

    # SubprocessAgentSandbox env scrubbing must strip GEMINI_API_KEY
    scrubbed = build_scrubbed_agent_env({"AVENGERS_ROLE": "market_researcher"})
    assert "GEMINI_API_KEY" not in scrubbed
    assert fake_secret not in json.dumps(scrubbed)


def test_gemini_error_classification_and_no_silent_fallback(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Verify all 8 required Gemini API failure classes are visible, classified, and redacted."""
    fake_key = "AIza" + "SySecretUnitKeyShouldBeRedacted999"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)

    req = ModelRequest(
        workspace_id="ws_1",
        task_id="tsk_1",
        role_id="market_researcher",
        operation="research.gather",
        payload={"stored_evidence": []},
        provider="gemini",
        model="gemini-3.5-flash-lite",
        execution_mode=ExecutionMode.LIVE_PROVIDER,
    )

    # 1. Invalid API key (HTTP 400 API_KEY_INVALID) -> ProviderAuthError + key redacted
    def transport_bad_key(*_args: Any) -> dict[str, Any]:
        raise _http_error(
            400,
            {
                "error": {
                    "code": 400,
                    "status": "INVALID_ARGUMENT",
                    "message": f"API key not valid: {fake_key}",
                }
            },
        )

    with pytest.raises(ProviderAuthError) as auth_exc:
        GeminiProviderAdapter(http_transport=transport_bad_key).invoke(req)
    assert fake_key not in str(auth_exc.value)
    assert "[REDACTED]" in str(auth_exc.value)

    # 2. Transient rate limit (HTTP 429 RPM) -> ProviderRateLimitError
    def transport_rate_limit(*_args: Any) -> dict[str, Any]:
        raise _http_error(
            429,
            {
                "error": {
                    "code": 429,
                    "status": "RESOURCE_EXHAUSTED",
                    "message": "Too many requests per minute",
                }
            },
        )

    with pytest.raises(ProviderRateLimitError):
        GeminiProviderAdapter(http_transport=transport_rate_limit).invoke(req)

    # 3. Free quota exhausted (HTTP 429 quota) -> ProviderQuotaExhaustedError
    def transport_quota(*_args: Any) -> dict[str, Any]:
        raise _http_error(
            429,
            {
                "error": {
                    "code": 429,
                    "status": "RESOURCE_EXHAUSTED",
                    "message": (
                        "You exceeded your current quota for generate_content_free_tier_requests"
                    ),
                }
            },
        )

    with pytest.raises(ProviderQuotaExhaustedError, match="owner approval"):
        GeminiProviderAdapter(http_transport=transport_quota).invoke(req)

    # 4. Timeout -> ProviderTimeoutError
    def transport_timeout(*_args: Any) -> dict[str, Any]:
        raise TimeoutError("timed out")

    with pytest.raises(ProviderTimeoutError):
        GeminiProviderAdapter(http_transport=transport_timeout).invoke(req)

    # 5. Network failure -> ProviderNetworkError
    def transport_network(*_args: Any) -> dict[str, Any]:
        raise urllib.error.URLError("DNS resolution failed")

    with pytest.raises(ProviderNetworkError):
        GeminiProviderAdapter(http_transport=transport_network).invoke(req)

    # 6. Model unavailable (404 & 503) -> ProviderUnavailableError
    def transport_404(*_args: Any) -> dict[str, Any]:
        raise _http_error(
            404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "Model not found"}}
        )

    with pytest.raises(ProviderUnavailableError) as u404:
        GeminiProviderAdapter(http_transport=transport_404).invoke(req)
    assert u404.value.retryable is False

    def transport_503(*_args: Any) -> dict[str, Any]:
        raise _http_error(
            503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "Overloaded"}}
        )

    with pytest.raises(ProviderUnavailableError) as u503:
        GeminiProviderAdapter(http_transport=transport_503).invoke(req)
    assert u503.value.retryable is True

    # 7. Malformed / safety-blocked / truncated / non-JSON -> ProviderMalformedResponseError
    for bad_resp in (
        {"promptFeedback": {"blockReason": "SAFETY"}},
        {"candidates": []},
        {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{}"}]}}]},
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not-json"}]}}]},
    ):
        with pytest.raises(ProviderMalformedResponseError):
            GeminiProviderAdapter(http_transport=lambda *_a, r=bad_resp: r).invoke(req)

    # 8. Quota exhaustion during agent execution transitions task to BLOCKED (escalated to owner)
    platform = AvengersPlatform(
        tmp_path / "quota_block.sqlite3", gemini_http_transport=transport_quota
    )
    try:
        owner = platform.bootstrap_owner()
        ws = platform.control_plane.create_workspace(
            actor=owner, slug="quota-ws", name="Quota WS", workspace_mode=WorkspaceMode.LIVE
        )
        appr = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=ws.id,
            action_class="budget.allocate",
            tier=1,
            scope={},
            rationale="ok",
        )
        platform.vledger.allocate_budget(
            actor=owner,
            workspace_id=ws.id,
            scope_type="workspace",
            scope_id=ws.id,
            limit_credits=200,
            period="fixed",
            approval_id=appr.id,
            idempotency_key="alloc-q",
        )
        goal = platform.orchestrator.create_goal(
            actor=owner,
            workspace_id=ws.id,
            title="G",
            objective="O",
            approved_budget_credits=100,
            idempotency_key="g-q",
        )
        orch = Actor(ActorType.ORCHESTRATOR, "agent:orchestrator", "orchestrator")
        task = platform.orchestrator.propose_task(
            actor=orch,
            workspace_id=ws.id,
            goal_id=goal["id"],
            task_type="research.gather",
            title="Research",
            owner_role_id="market_researcher",
            reviewer_role_id="fact_checker",
            bounty_credits=50,
            inputs={"sources": LIVE_PUBLIC_MARVEL_SOURCES},
            acceptance_criteria=["cited"],
            idempotency_key="t-q",
        )
        p_appr = platform.control_plane.create_approval(
            actor=owner,
            workspace_id=ws.id,
            action_class="plan.approve",
            tier=1,
            scope={},
            rationale="ok",
        )
        platform.orchestrator.approve_task(
            actor=owner, workspace_id=ws.id, task_id=task["id"], approval_id=p_appr.id
        )
        platform.orchestrator.assign_task(actor=orch, workspace_id=ws.id, task_id=task["id"])

        with pytest.raises(ProviderQuotaExhaustedError):
            platform.runtime.run_market_researcher(
                workspace_id=ws.id,
                task_id=task["id"],
                source_inputs=LIVE_PUBLIC_MARVEL_SOURCES,
                idempotency_key="sub-q",
                execution_backend="gemini",
            )
        failed_task = platform.orchestrator.get_task(ws.id, task["id"])
        assert failed_task["state"] == str(TaskState.BLOCKED)
        assert failed_task["escalation_owner"] == "human_owner"
        assert failed_task["output"] is None
    finally:
        platform.close()


def test_gemini_four_agent_workflow_wiring_telemetry_and_dashboard_no_secret_leak(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Verify all 4 agents run via Gemini adapter, preserve governance, and never leak keys."""
    fake_key = "AIza" + "SySimulatedWorkflowTestKey777777"
    monkeypatch.setenv("GEMINI_API_KEY", fake_key)
    seen_calls: list[dict[str, Any]] = []

    def transport(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        assert url.startswith("https://generativelanguage.googleapis.com/v1beta/models/")
        assert fake_key not in url  # API key must travel in header only, never URL
        assert headers.get("x-goog-api-key") == fake_key

        user_envelope = json.loads(body["contents"][0]["parts"][0]["text"])
        role_id = user_envelope["role_id"]
        op = user_envelope["operation"]
        payload = user_envelope["payload"]
        sys_text = body["systemInstruction"]["parts"][0]["text"]
        assert sys_text == ROLE_SYSTEM_INSTRUCTIONS[role_id]

        model_id = url.split("/models/")[1].split(":")[0]
        seen_calls.append({"role_id": role_id, "operation": op, "model": model_id})

        if role_id == "orchestrator":
            out: dict[str, Any] = {
                "goal_id": payload["goal_id"],
                "plan_rationale": "Bounded 3-stage Marvel canon audit",
                "total_bounty_credits": 240,
                "tasks": [
                    {
                        "task_type": "research.gather",
                        "title": "Gather Marvel canon & rumour sources",
                        "owner_role_id": "market_researcher",
                        "reviewer_role_id": "fact_checker",
                        "bounty_credits": 80,
                        "acceptance_criteria": ["Cite stored evidence_ids"],
                    },
                    {
                        "task_type": "analysis.synthesize",
                        "title": "Synthesize MCU canon opportunity matrix",
                        "owner_role_id": "specialist_analyst",
                        "reviewer_role_id": "fact_checker",
                        "bounty_credits": 80,
                        "acceptance_criteria": ["Separate canon from rumour"],
                    },
                    {
                        "task_type": "audit.fact_check",
                        "title": "Audit analyst citations and rights",
                        "owner_role_id": "fact_checker",
                        "reviewer_role_id": "orchestrator",
                        "bounty_credits": 80,
                        "acceptance_criteria": ["Verify hashes, rights, and canon tags"],
                    },
                ],
            }
        elif role_id == "market_researcher":
            evs = payload["stored_evidence"]
            out = {
                "summary": f"Grounded brief covering {len(evs)} Marvel sources.",
                "evidence_ids": [e["id"] for e in evs],
                "claims": [
                    {
                        "statement": f"[{e['canon_class']}] {e['excerpt']}",
                        "evidence_ids": [e["id"]],
                        "canon_class": e["canon_class"],
                        "origin_group": e["origin_group"],
                    }
                    for e in evs
                ],
                "unknowns": ["Bounded to provided public excerpts."],
            }
        elif role_id == "specialist_analyst":
            evs = payload["stored_evidence"]
            out = {
                "findings": [
                    {
                        "statement": "MCU film phases and Earth-616 comics remain distinct canons.",
                        "evidence_ids": [evs[0]["id"], evs[1]["id"]],
                        "origin_groups": [evs[0]["origin_group"], evs[1]["origin_group"]],
                        "confidence": "moderate",
                        "limitations": ["No live traffic data connected."],
                    }
                ],
                "opportunities": [
                    {
                        "title": "MCU vs Earth-616 Canon Explainer",
                        "rationale": "Grounded in official Marvel catalog and comics records.",
                        "supporting_evidence_ids": [evs[0]["id"], evs[1]["id"]],
                        "risks": ["Avoid mixing fan rumours into canon timelines."],
                    }
                ],
                "assumptions": ["Audience search demand requires approved post-MVP analytics."],
            }
        elif role_id == "fact_checker":
            target_out = payload["target_output"]
            findings = target_out.get("findings", [])
            out = {
                "target_task_id": payload["target_task_id"],
                "verdict": "pass",
                "checked_claims": [
                    {
                        "claim_index": idx,
                        "status": "supported",
                        "evidence_ids": f["evidence_ids"],
                        "notes": "Verified hash, rights, and canon classification.",
                    }
                    for idx, f in enumerate(findings)
                ],
                "correction_criteria": [],
                "safety_flags": [],
            }
        else:
            raise AssertionError(f"Unexpected role {role_id}")

        return {
            "modelVersion": f"{model_id}-001",
            "responseId": f"resp_{role_id}_001",
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(out)}]}}
            ],
            "usageMetadata": {
                "promptTokenCount": 120,
                "candidatesTokenCount": 80,
                "thoughtsTokenCount": 25,
                "totalTokenCount": 225,
            },
        }

    platform = AvengersPlatform(tmp_path / "gemini_e2e.sqlite3", gemini_http_transport=transport)
    try:
        owner = platform.bootstrap_owner()
        result = run_gemini_workforce_workflow(platform, owner, workspace_slug="marvel-gemini-unit")

        assert [c["role_id"] for c in seen_calls] == [
            "orchestrator",
            "market_researcher",
            "specialist_analyst",
            "fact_checker",
        ]
        assert result["provider"] == "gemini"
        assert result["billing_tier"] == "free_tier"
        assert result["fact_check_verdict"] == "pass"
        assert result["actual_cost_micros"] == 0
        assert result["virtual_trial_balance"] == 0
        assert result["audit_chain_valid"] is True
        assert result["token_usage"]["total_tokens"] == 900  # 4 agents * 225
        assert result["token_usage"]["run_count"] == 4

        # Verify each role used its exact configured Gemini model
        for role_id, expected_model in DEFAULT_GEMINI_ROLE_MODELS.items():
            tel = result["agent_runs"][role_id]
            assert tel["provider"] == "gemini"
            assert tel["model"] == expected_model
            assert tel["model_version"] == f"{expected_model}-001"
            assert tel["actual_cost_micros"] == 0

        # Verify HTTP /health and /summary expose telemetry without EVER exposing GEMINI_API_KEY
        server = create_control_plane_server(platform, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                health_raw = r.read().decode("utf-8")
                health_json = json.loads(health_raw)
            assert health_json["ai_provider"]["provider"] == "gemini"
            assert health_json["ai_provider"]["api_key_configured"] is True
            assert fake_key not in health_raw

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/v1/workspaces/{result['workspace_id']}/summary",
                headers={"X-Owner-Token": str(owner.owner_session_token)},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                summary_raw = r.read().decode("utf-8")
                summary_json = json.loads(summary_raw)
            assert summary_json["token_usage"]["total_tokens"] == 900
            assert len(summary_json["model_runs"]) == 4
            assert all(run["provider"] == "gemini" for run in summary_json["model_runs"])
            assert fake_key not in summary_raw
        finally:
            server.shutdown()
            server.server_close()

        # Verify secret never leaked into any audit event
        all_events = platform.audit.list_events(limit=500)
        assert fake_key not in json.dumps(all_events)
    finally:
        platform.close()


def test_gemini_transient_503_retry_and_google_bearer_endpoint(monkeypatch: Any) -> None:
    """Verify bounded HTTP 503 retry and Google Bearer endpoint parsing on Gemini host only."""
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyBearerRetryUnitKey123456")
    attempts = {"count": 0}

    def flaky_bearer(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        assert url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        assert headers["Authorization"].startswith("Bearer ")
        assert body["reasoning_effort"] == "low"
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise _http_error(
                503,
                [{"error": {"code": 503, "status": "UNAVAILABLE", "message": "High demand"}}],
            )
        return {
            "id": "resp_bearer_retry_ok",
            "model": "gemini-4-hydrogen",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": json.dumps({"ok": True})},
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 150},
        }

    adapter = GeminiProviderAdapter(
        http_transport=flaky_bearer,
        auth_mode="bearer",
        max_transient_retries=2,
        retry_backoff_seconds=0.0,
    )
    req = ModelRequest(
        workspace_id="ws_r",
        task_id="tsk_r",
        role_id="orchestrator",
        operation="plan.decompose",
        payload={"goal_id": "g1"},
        provider="gemini",
        model="gemini-4-hydrogen",
        execution_mode=ExecutionMode.LIVE_PROVIDER,
    )
    res = adapter.invoke(req)
    assert attempts["count"] == 2
    assert res["output"] == {"ok": True}
    assert res["model_version"] == "gemini-4-hydrogen"
    assert res["thoughts_tokens"] == 30
    assert res["actual_cost_micros"] == 0
    assert res["billing_tier"] == "free_tier"
