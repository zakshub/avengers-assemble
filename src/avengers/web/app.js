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
  if (["paused", "review", "submitted", "rumour", "draft"].includes(s)) {
    return `<span class="badge badge-warn">${escapeHtml(s)}</span>`;
  }
  if (["stopped", "failed", "rejected", "blocked", "cancelled"].includes(s)) {
    return `<span class="badge badge-danger">${escapeHtml(s)}</span>`;
  }
  return `<span class="badge badge-neutral">${escapeHtml(s)}</span>`;
}

async function refreshHealth() {
  try {
    const h = await apiFetch("/health");
    const hb = document.getElementById("healthBadge");
    hb.textContent = `Control Plane OK · Schema v${h.schema_version}`;
    hb.className = "badge badge-ok";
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
    opt.textContent = "No workspaces yet — click Run Controlled Marvel Baseline";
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

  document.getElementById("kpiActualUsd").textContent = formatMicrosUsd(data.actual_cost_micros);
  document.getElementById("kpiActualMicros").textContent =
    `${data.actual_cost_micros} micro-USD · ${data.actual_cost_entries.length} recorded run(s)`;

  document.getElementById("kpiTasks").textContent = `${data.task_count} task(s)`;
  document.getElementById("kpiAuditCount").textContent =
    `${data.audit_events.length} workspace / ${data.audit_total_chain_events ?? data.audit_events.length} total · chain=${data.audit_chain_valid ? "valid" : "BROKEN"}`;

  // Tasks table
  const tasksBody = document.getElementById("tasksBody");
  tasksBody.innerHTML = (data.tasks || [])
    .map(
      (t) => `<tr>
        <td><strong>${escapeHtml(t.title)}</strong><div class="muted mono">${escapeHtml(t.id)}</div></td>
        <td class="mono">${escapeHtml(t.task_type)}</td>
        <td class="mono">${escapeHtml(t.owner_role_id)}</td>
        <td class="mono">${escapeHtml(t.reviewer_role_id || "—")}</td>
        <td>${stateBadge(t.state)}</td>
        <td class="mono">${escapeHtml(t.bounty_credits)}</td>
        <td class="mono">${escapeHtml(t.attempt_count)}/${escapeHtml(t.max_attempts)} · rev ${escapeHtml(t.revision_count)}</td>
      </tr>`
    )
    .join("");

  // Virtual Ledger table
  const vBody = document.getElementById("virtualLedgerBody");
  vBody.innerHTML = Object.entries(vb)
    .map(
      ([acct, bal]) =>
        `<tr><td class="mono">${escapeHtml(acct)}</td><td class="num mono">${escapeHtml(bal)}</td></tr>`
    )
    .join("");

  // Actual Cost table
  const aBody = document.getElementById("actualCostBody");
  const costEntries = data.actual_cost_entries || [];
  aBody.innerHTML = costEntries.length
    ? costEntries
        .map(
          (c) => `<tr>
            <td class="mono">${escapeHtml(c.provider)}/${escapeHtml(c.model)}</td>
            <td class="mono">${escapeHtml(c.execution_mode)}</td>
            <td class="num mono">${escapeHtml(c.amount_micros)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="3" class="muted">No actual expenditure entries recorded ($0.00).</td></tr>`;

  // Evidence table
  const eBody = document.getElementById("evidenceBody");
  const evItems = data.evidence || [];
  eBody.innerHTML = evItems.length
    ? evItems
        .map(
          (ev) => `<tr>
            <td><strong>${escapeHtml(ev.source_ref)}</strong><div class="muted">${escapeHtml(ev.excerpt)}</div></td>
            <td class="mono">${escapeHtml(ev.origin_group)}</td>
            <td>${stateBadge(ev.canon_class)}</td>
            <td class="mono">${escapeHtml(ev.rights_status)}</td>
            <td>${stateBadge(ev.review_status)}</td>
            <td class="mono">${escapeHtml(String(ev.integrity_hash).slice(0, 12))}…</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="muted">No evidence records in this workspace.</td></tr>`;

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

  // Audit table (latest first for readability)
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
