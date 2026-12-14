"use strict";

const TOKEN_STORAGE_KEY = "avengers_owner_session_token";
let activeWorkspaceId = null;

function getToken() {
  return window.sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function setToken(tok) {
  if (tok) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, tok);
  } else {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  const tok = getToken();
  if (tok) {
    headers["X-Owner-Token"] = tok;
  }
  const resp = await fetch(path, Object.assign({}, options, { headers }));
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.message || data.error || `HTTP ${resp.status}`);
  }
  return data;
}

function showBanner(msg, kind = "ok") {
  const el = document.getElementById("bannerNotice");
  el.textContent = msg;
  el.className = `alert ${kind === "danger" ? "alert-danger" : "alert-ok"}`;
}

function formatMicrosUsd(micros) {
  return `$${(Number(micros || 0) / 1_000_000).toFixed(4)}`;
}

function stateBadge(state) {
  const s = String(state || "").toLowerCase();
  if (["active", "closed", "accepted", "verified", "promoted", "pass"].includes(s)) {
    return `<span class="badge badge-ok">${escapeHtml(s)}</span>`;
  }
  if (["paused", "review", "submitted", "rumour", "draft", "proposed", "approved"].includes(s)) {
    return `<span class="badge badge-warn">${escapeHtml(s)}</span>`;
  }
  if (["stopped", "failed", "rejected", "blocked", "cancelled"].includes(s)) {
    return `<span class="badge badge-danger">${escapeHtml(s)}</span>`;
  }
  return `<span class="badge badge-neutral">${escapeHtml(s)}</span>`;
}

function taskActionButtons(t) {
  const btns = [];
  const tid = escapeHtml(t.id);
  if (t.state === "proposed") {
    btns.push(`<button type="button" class="btn btn-primary btn-sm" data-task-action="approve" data-task-id="${tid}">Approve &amp; Escrow</button>`);
    btns.push(`<button type="button" class="btn btn-ghost btn-sm" data-task-action="cancel" data-task-id="${tid}">Cancel</button>`);
  } else if (["approved", "rejected", "failed", "blocked"].includes(t.state)) {
    btns.push(`<button type="button" class="btn btn-secondary btn-sm" data-task-action="run" data-task-id="${tid}">Run in Sandbox</button>`);
    btns.push(`<button type="button" class="btn btn-ghost btn-sm" data-task-action="cancel" data-task-id="${tid}">Cancel &amp; Refund</button>`);
  } else if (["submitted", "review"].includes(t.state)) {
    btns.push(`<button type="button" class="btn btn-success btn-sm" data-task-action="accept" data-task-id="${tid}">Accept &amp; Settle</button>`);
    btns.push(`<button type="button" class="btn btn-danger btn-sm" data-task-action="open-reject" data-task-id="${tid}">Reject</button>`);
  }
  btns.push(`<button type="button" class="btn btn-ghost btn-sm" data-task-action="timeline" data-task-id="${tid}">Timeline</button>`);
  return `<div class="action-row">${btns.join("")}</div>`;
}

async function refreshHealth() {
  try {
    const h = await apiFetch("/health");
    const hb = document.getElementById("healthBadge");
    hb.textContent = `Control Plane OK · Schema v${h.schema_version}`;
    hb.className = "badge badge-ok";
    const pb = document.getElementById("providerBadge");
    if (pb && h.ai_provider) {
      const configured = Boolean(h.ai_provider.api_key_configured);
      pb.textContent = configured
        ? `Gemini Only · Key Ready (${h.ai_provider.billing_tier})`
        : `Gemini Only · Key Not Set (${h.ai_provider.billing_tier})`;
      pb.className = configured ? "badge badge-ok" : "badge badge-warn";
    }
    const cb = document.getElementById("chainBadge");
    cb.textContent = h.audit_chain_valid ? "Audit Chain: SHA-256 Verified" : "Audit Chain: BROKEN";
    cb.className = h.audit_chain_valid ? "badge badge-ok" : "badge badge-danger";
  } catch (err) {
    const hb = document.getElementById("healthBadge");
    hb.textContent = `Health Error: ${err.message}`;
    hb.className = "badge badge-danger";
  }
}

async function loadWorkspaces() {
  const data = await apiFetch("/api/v1/workspaces");
  const select = document.getElementById("workspaceSelect");
  select.innerHTML = "";
  const list = data.workspaces || [];
  if (!list.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "No workspaces yet — click + New Workspace or Run Marvel Baseline";
    select.appendChild(opt);
    activeWorkspaceId = null;
    return;
  }
  for (const ws of list) {
    const opt = document.createElement("option");
    opt.value = ws.id;
    opt.textContent = `${ws.name} [${ws.execution_state}]`;
    select.appendChild(opt);
  }
  if (!activeWorkspaceId || !list.some((w) => w.id === activeWorkspaceId)) {
    activeWorkspaceId = list[list.length - 1].id;
  }
  select.value = activeWorkspaceId;
  await loadSummary(activeWorkspaceId);
}

async function loadSummary(wsId) {
  if (!wsId) return;
  const data = await apiFetch(`/api/v1/workspaces/${encodeURIComponent(wsId)}/summary`);
  const ws = data.workspace;
  document.getElementById("kpiState").innerHTML = stateBadge(ws.execution_state);
  document.getElementById("kpiProfile").textContent =
    `${ws.domain_profile} · ${ws.workspace_mode}` +
    (ws.stop_reason ? ` · Reason: ${ws.stop_reason}` : "");

  const vb = data.virtual_balances || {};
  document.getElementById("kpiVirtualBudget").textContent = `${vb.workspace_budget ?? 0} cr`;
  document.getElementById("kpiTrialBalance").textContent =
    `Trial balance: ${data.virtual_trial_balance} cr (must equal 0)`;

  const tok = data.token_usage || {};
  document.getElementById("kpiActualUsd").textContent = formatMicrosUsd(data.actual_cost_micros);
  document.getElementById("kpiActualMicros").textContent =
    `${data.actual_cost_micros} micro-USD · ${tok.total_tokens ?? 0} tokens · ${data.actual_cost_entries.length} run(s)`;

  document.getElementById("kpiTasks").textContent = `${data.task_count} task(s)`;
  document.getElementById("kpiAuditCount").textContent =
    `${data.audit_events.length} workspace / ${data.audit_total_chain_events ?? data.audit_events.length} total · chain=${data.audit_chain_valid ? "valid" : "BROKEN"}`;

  // Tasks table + competition dropdown
  const tasks = data.tasks || [];
  const tasksBody = document.getElementById("tasksBody");
  tasksBody.innerHTML = tasks.length
    ? tasks
        .map((t) => {
          const extraNote = t.correction_criteria
            ? `<div class="muted" style="color:var(--crimson);">Correction: ${escapeHtml(t.correction_criteria.join("; "))}</div>`
            : t.failure_reason
              ? `<div class="muted" style="color:var(--crimson);">Failure: ${escapeHtml(t.failure_reason)}</div>`
              : t.blocker_reason
                ? `<div class="muted" style="color:var(--amber);">Blocked: ${escapeHtml(t.blocker_reason)}</div>`
                : t.output && t.output.verdict
                  ? `<div class="muted">Fact-Check Verdict: ${stateBadge(t.output.verdict)}</div>`
                  : "";
          return `<tr>
            <td>
              <strong>${escapeHtml(t.title)}</strong>
              <div class="muted mono">${escapeHtml(t.id)} · ${escapeHtml(t.task_type)}</div>
              ${extraNote}
            </td>
            <td class="mono">
              <div>Owner: ${escapeHtml(t.owner_role_id)}</div>
              <div class="muted">Rev: ${escapeHtml(t.reviewer_role_id || "—")}</div>
            </td>
            <td>${stateBadge(t.state)}</td>
            <td class="mono">${escapeHtml(t.bounty_credits)} cr</td>
            <td class="mono">${escapeHtml(t.attempt_count)}/${escapeHtml(t.max_attempts)} · rev ${escapeHtml(t.revision_count)}</td>
            <td>${taskActionButtons(t)}</td>
          </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="muted">No tasks yet. Click <strong>+ New Research Goal</strong> to propose a bounded 3-task plan.</td></tr>`;

  const compSelect = document.getElementById("compTaskSelect");
  compSelect.innerHTML = tasks.length
    ? tasks
        .map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.title)} (${escapeHtml(t.state)})</option>`)
        .join("")
    : `<option value="">Create a task first</option>`;

  // Virtual Ledger table
  const vBody = document.getElementById("virtualLedgerBody");
  vBody.innerHTML = Object.keys(vb).length
    ? Object.entries(vb)
        .map(
          ([acct, bal]) =>
            `<tr><td class="mono">${escapeHtml(acct)}</td><td class="num mono">${escapeHtml(bal)}</td></tr>`
        )
        .join("")
    : `<tr><td colspan="2" class="muted">No virtual accounts initialized yet. Allocate virtual credits above.</td></tr>`;

  // Actual Cost & Token table
  const aBody = document.getElementById("actualCostBody");
  const costEntries = data.actual_cost_entries || [];
  aBody.innerHTML = costEntries.length
    ? costEntries
        .map(
          (c) => `<tr>
            <td class="mono">${escapeHtml(c.provider)}/${escapeHtml(c.model_version || c.model)}</td>
            <td class="mono">${escapeHtml(c.billing_tier || c.execution_mode)}</td>
            <td class="num mono">${escapeHtml(c.input_tokens ?? 0)} / ${escapeHtml(c.output_tokens ?? 0)}</td>
            <td class="num mono">${escapeHtml(c.amount_micros)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="muted">No actual expenditure entries recorded ($0.00).</td></tr>`;

  // Evidence table with explicit 3-stage Promote to Memory gate
  const eBody = document.getElementById("evidenceBody");
  const evItems = data.evidence || [];
  eBody.innerHTML = evItems.length
    ? evItems
        .map((ev) => {
          let actionHtml = `<span class="muted">Fact-Check required</span>`;
          if (ev.review_status === "verified") {
            actionHtml = `<button type="button" class="btn btn-success btn-sm" data-ev-promote="${escapeHtml(ev.id)}">Promote to Memory</button>`;
          } else if (ev.review_status === "promoted") {
            actionHtml = `<span class="badge badge-ok">Canonical</span>`;
          }
          return `<tr>
            <td><strong>${escapeHtml(ev.source_ref)}</strong><div class="muted">${escapeHtml(ev.excerpt)}</div></td>
            <td class="mono">${escapeHtml(ev.origin_group)}</td>
            <td>${stateBadge(ev.canon_class)}</td>
            <td class="mono">${escapeHtml(ev.rights_status)}</td>
            <td>${stateBadge(ev.review_status)}</td>
            <td class="mono">${escapeHtml(String(ev.integrity_hash).slice(0, 12))}…</td>
            <td>${actionHtml}</td>
          </tr>`;
        })
        .join("")
    : `<tr><td colspan="7" class="muted">No evidence records in this workspace yet.</td></tr>`;

  // Canonical Memory panel
  const memItems = data.canonical_memory || [];
  document.getElementById("canonicalMemoryList").innerHTML = memItems.length
    ? memItems
        .map(
          (m) => `<div class="item-box">
            <h4>${escapeHtml(m.summary)} ${stateBadge(m.canon_class)}</h4>
            <div class="muted mono">
              source=${escapeHtml(m.source_ref)} · origin=${escapeHtml(m.origin_group)} ·
              approved_by=${escapeHtml(m.promoted_by)} (${escapeHtml(m.approval_id)})
            </div>
          </div>`
        )
        .join("")
    : `<div class="muted">No evidence has been promoted to canonical workspace memory yet.</div>`;

  // Competitions list
  const comps = data.competitions || [];
  document.getElementById("competitionsList").innerHTML = comps.length
    ? comps
        .slice()
        .reverse()
        .map((c) => {
          const rows = (c.evaluations || [])
            .map(
              (ev) => `<tr>
                <td class="mono">${escapeHtml(ev.candidate_id)}</td>
                <td class="mono">${escapeHtml(ev.provider)}/${escapeHtml(ev.model)}</td>
                <td>${stateBadge(ev.verdict)}</td>
                <td class="mono">${escapeHtml(ev.supported_claims)}</td>
                <td class="mono">${escapeHtml(ev.defect_count)}</td>
                <td class="mono">${escapeHtml(ev.score)}</td>
              </tr>`
            )
            .join("");
          return `<div class="item-box">
            <div class="card-head">
              <h4>Competition <code class="mono">${escapeHtml(c.id)}</code> · Winner: <span class="badge badge-ok">${escapeHtml(c.winner_candidate_id || "none")}</span></h4>
              <span class="badge badge-neutral">consensus_not_proof=${escapeHtml(c.consensus_not_proof_verified)}</span>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>Candidate</th><th>Model</th><th>Audit Verdict</th><th>Cited Claims</th><th>Defects</th><th>Score</th></tr></thead>
                <tbody>${rows}</tbody>
              </table>
            </div>
          </div>`;
        })
        .join("")
    : `<div class="muted">No candidate competitions run yet in this workspace.</div>`;

  // Contracts & Evaluations
  const contractsRes = await apiFetch("/api/v1/contracts");
  document.getElementById("contractsList").innerHTML = (contractsRes.contracts || [])
    .map(
      (c) => `<div class="item-box">
        <h4><span class="mono">${escapeHtml(c.role_id)}</span> · v${escapeHtml(c.version)}</h4>
        <div class="muted">${escapeHtml(c.purpose)}</div>
        <div class="mono" style="font-size:12px;">Tools: ${escapeHtml(c.allowed_tools.join(", "))} · Cap: ${escapeHtml(c.paid_spend_ceiling_micros)} micros</div>
      </div>`
    )
    .join("");

  const evals = data.evaluations || [];
  document.getElementById("evaluationsList").innerHTML = evals.length
    ? evals
        .map(
          (ev) => `<div class="item-box">
            <h4><span class="mono">${escapeHtml(ev.role_id)}</span> — Score ${escapeHtml(ev.composite_score)}/100</h4>
            <div class="muted">${escapeHtml(ev.rubric_version)} · sample_size=${escapeHtml(ev.sample_size)} · budget_review_eligible=${escapeHtml(ev.eligible_for_budget_review)}</div>
            <div class="muted">${escapeHtml(ev.notes)}</div>
          </div>`
        )
        .join("")
    : `<div class="muted">No role evaluations recorded yet.</div>`;

  // Audit table (latest first)
  const aEvents = (data.audit_events || []).slice().reverse().slice(0, 50);
  document.getElementById("auditBody").innerHTML = aEvents
    .map(
      (e) => `<tr>
        <td class="mono">${escapeHtml(e.seq)}</td>
        <td class="mono">${escapeHtml(e.timestamp_utc)}</td>
        <td class="mono">${escapeHtml(e.actor_type)}:${escapeHtml(e.actor_id)}</td>
        <td class="mono">${escapeHtml(e.event_type)}</td>
        <td class="mono">${escapeHtml(String(e.event_hash).slice(0, 14))}…</td>
      </tr>`
    )
    .join("");
}

async function openTimelineModal(taskId) {
  if (!activeWorkspaceId) return;
  try {
    const tl = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/tasks/${encodeURIComponent(taskId)}/timeline`
    );
    document.getElementById("timelineTitle").textContent = `Reconstructed Timeline · ${taskId}`;
    document.getElementById("timelineMeta").textContent =
      `SHA-256 Chain Valid: ${tl.chain_valid} · Events: ${tl.event_count}`;
    document.getElementById("timelineBody").innerHTML = (tl.events || [])
      .map(
        (e) => `<tr>
          <td class="mono">${escapeHtml(e.seq)}</td>
          <td class="mono">${escapeHtml(e.timestamp_utc)}</td>
          <td class="mono">${escapeHtml(e.actor_type)}:${escapeHtml(e.actor_id)}</td>
          <td class="mono">${escapeHtml(e.event_type)}</td>
          <td class="mono">${escapeHtml(String(e.event_hash).slice(0, 14))}…</td>
        </tr>`
      )
      .join("");
    document.getElementById("timelineModal").classList.remove("hidden");
  } catch (err) {
    showBanner(`Timeline error: ${err.message}`, "danger");
  }
}

async function unlockDashboard() {
  const errBox = document.getElementById("authError");
  errBox.classList.add("hidden");
  try {
    await loadWorkspaces();
    document.getElementById("dashboard").classList.remove("hidden");
    document.getElementById("logoutBtn").classList.remove("hidden");
    document.getElementById("tokenInput").value = "";
  } catch (err) {
    setToken("");
    document.getElementById("dashboard").classList.add("hidden");
    errBox.textContent = `Authentication failed: ${err.message}`;
    errBox.classList.remove("hidden");
  }
}

document.getElementById("authForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const val = document.getElementById("tokenInput").value.trim();
  if (!val) return;
  setToken(val);
  await unlockDashboard();
});

document.getElementById("logoutBtn").addEventListener("click", () => {
  setToken("");
  document.getElementById("dashboard").classList.add("hidden");
  document.getElementById("logoutBtn").classList.add("hidden");
});

document.getElementById("workspaceSelect").addEventListener("change", async (e) => {
  activeWorkspaceId = e.target.value;
  await loadSummary(activeWorkspaceId);
});

document.getElementById("refreshBtn").addEventListener("click", async () => {
  await refreshHealth();
  await loadWorkspaces();
});

document.getElementById("toggleNewWsBtn").addEventListener("click", () => {
  document.getElementById("newWsPanel").classList.toggle("hidden");
});

document.getElementById("closeNewWsBtn").addEventListener("click", () => {
  document.getElementById("newWsPanel").classList.add("hidden");
});

document.getElementById("newWsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/v1/workspaces", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("wsNameInput").value.trim(),
        slug: document.getElementById("wsSlugInput").value.trim(),
        domain_profile: document.getElementById("wsProfileInput").value,
        workspace_mode: document.getElementById("wsModeInput").value,
        initial_budget_credits: Number(document.getElementById("wsBudgetInput").value),
      }),
    });
    activeWorkspaceId = res.id;
    document.getElementById("newWsPanel").classList.add("hidden");
    document.getElementById("newWsForm").reset();
    document.getElementById("wsBudgetInput").value = "400";
    showBanner(`Created workspace '${res.name}' (${res.domain_profile}) at $0.00 real spend.`);
    await refreshHealth();
    await loadWorkspaces();
  } catch (err) {
    showBanner(`Workspace creation failed: ${err.message}`, "danger");
  }
});

document.getElementById("toggleNewGoalBtn").addEventListener("click", () => {
  document.getElementById("newGoalForm").classList.toggle("hidden");
});

document.getElementById("newGoalForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!activeWorkspaceId) {
    showBanner("Create or select a workspace first.", "danger");
    return;
  }
  const backendEl = document.getElementById("executionBackendSelect");
  const executionBackend = backendEl ? backendEl.value : "deterministic_local";
  try {
    const res = await apiFetch(`/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/goals`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: document.getElementById("goalTitleInput").value.trim(),
        objective: document.getElementById("goalObjInput").value.trim(),
        bounty_per_task: Number(document.getElementById("goalBountyInput").value),
        execution_backend: executionBackend,
      }),
    });
    document.getElementById("newGoalForm").classList.add("hidden");
    document.getElementById("newGoalForm").reset();
    document.getElementById("goalBountyInput").value = "50";
    showBanner(
      `Goal '${res.goal.title}' proposed with ${res.tasks.length} bounded tasks (${executionBackend}).`
    );
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Goal creation failed: ${err.message}`, "danger");
  }
});

document.getElementById("topUpBudgetForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!activeWorkspaceId) return;
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/budgets`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          credits: Number(document.getElementById("topUpCreditsInput").value),
          rationale: document.getElementById("topUpRationaleInput").value.trim(),
        }),
      }
    );
    showBanner(`Allocated ${res.limit_credits} non-monetary virtual credits (tx ${res.tx_id}).`);
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Budget allocation failed: ${err.message}`, "danger");
  }
});

document.getElementById("tasksBody").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-task-action]");
  if (!btn || !activeWorkspaceId) return;
  const action = btn.dataset.taskAction;
  const taskId = btn.dataset.taskId;

  if (action === "timeline") {
    await openTimelineModal(taskId);
    return;
  }
  if (action === "open-reject") {
    document.getElementById("rejectTaskIdInput").value = taskId;
    document.getElementById("rejectTaskForm").classList.remove("hidden");
    document.getElementById("rejectCriteriaInput").focus();
    return;
  }
  const backendEl = document.getElementById("executionBackendSelect");
  const reqPayload =
    action === "run" && backendEl ? { execution_backend: backendEl.value } : {};
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/tasks/${encodeURIComponent(taskId)}/${action}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reqPayload),
      }
    );
    showBanner(`Task ${taskId} → '${res.task.state}'.`);
    await refreshHealth();
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Task action '${action}' failed: ${err.message}`, "danger");
  }
});

document.getElementById("cancelRejectBtn").addEventListener("click", () => {
  document.getElementById("rejectTaskForm").classList.add("hidden");
});

document.getElementById("rejectTaskForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!activeWorkspaceId) return;
  const taskId = document.getElementById("rejectTaskIdInput").value;
  const criteria = document.getElementById("rejectCriteriaInput").value.trim();
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/tasks/${encodeURIComponent(taskId)}/reject`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ correction_criteria: [criteria] }),
      }
    );
    document.getElementById("rejectTaskForm").classList.add("hidden");
    document.getElementById("rejectCriteriaInput").value = "";
    showBanner(`Task ${taskId} rejected (${res.task.state}); virtual bounty remains escrowed.`);
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Reject failed: ${err.message}`, "danger");
  }
});

document.getElementById("evidenceBody").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-ev-promote]");
  if (!btn || !activeWorkspaceId) return;
  const evId = btn.dataset.evPromote;
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/evidence/${encodeURIComponent(evId)}/promote`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      }
    );
    showBanner(`Promoted verified evidence ${res.evidence_id} to canonical memory (${res.id}).`);
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Memory promotion failed: ${err.message}`, "danger");
  }
});

document.getElementById("competitionForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!activeWorkspaceId) return;
  const taskId = document.getElementById("compTaskSelect").value;
  if (!taskId) {
    showBanner("Create and run a research task first so stored evidence exists.", "danger");
    return;
  }
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/competitions`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: taskId }),
      }
    );
    showBanner(
      `Competition ${res.id} judged: winner='${res.winner_candidate_id}' (verified minority beat uncited consensus).`
    );
    await loadSummary(activeWorkspaceId);
  } catch (err) {
    showBanner(`Competition failed: ${err.message}`, "danger");
  }
});

document.getElementById("closeTimelineBtn").addEventListener("click", () => {
  document.getElementById("timelineModal").classList.add("hidden");
});

document.getElementById("runDemoBtn").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/v1/workspaces/run-demo", { method: "POST" });
    activeWorkspaceId = res.workspace_id;
    showBanner(
      `Controlled Marvel baseline completed ($0.00 spend, verdict=${res.fact_check_verdict}, ${res.audit_event_count} verified audit events).`
    );
    await refreshHealth();
    await loadWorkspaces();
  } catch (err) {
    showBanner(`Demo failed: ${err.message}`, "danger");
  }
});

async function workspaceAction(action, body) {
  if (!activeWorkspaceId) return;
  try {
    const res = await apiFetch(
      `/api/v1/workspaces/${encodeURIComponent(activeWorkspaceId)}/${action}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    );
    showBanner(`Workspace ${res.workspace_id} is now '${res.execution_state}'.`);
    await loadWorkspaces();
  } catch (err) {
    showBanner(`Control action failed: ${err.message}`, "danger");
  }
}

document.getElementById("pauseBtn").addEventListener("click", () => {
  workspaceAction("pause", { reason: "Owner paused via Control Center UI" });
});

document.getElementById("stopBtn").addEventListener("click", () => {
  workspaceAction("stop", { reason: "Owner triggered Emergency Stop via Control Center UI" });
});

document.getElementById("resumeBtn").addEventListener("click", () => {
  workspaceAction("resume", { rationale: "Owner resumed via Control Center UI" });
});

document.getElementById("verifyChainBtn").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/v1/audit/verify");
    showBanner(
      `Audit chain verified: valid=${res.valid}, events=${res.event_count}, broken_seq=${res.broken_seq}`,
      res.valid ? "ok" : "danger"
    );
    await refreshHealth();
  } catch (err) {
    showBanner(`Verification failed: ${err.message}`, "danger");
  }
});

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.remove("hidden");
  });
});

refreshHealth();
if (getToken()) {
  unlockDashboard();
}
