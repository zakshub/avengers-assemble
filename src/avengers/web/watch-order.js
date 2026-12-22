/**
 * Asset A: Avengers: Doomsday Watch Order Checklist
 *
 * Governance invariants:
 * - Strictly IN-MEMORY progress only (zero localStorage, zero cookies, zero analytics).
 * - Unknown/unresolved runtimes are NEVER treated as 0 or summed into verified minutes.
 * - Skipped items are excluded from remaining time and never counted as watched.
 * - Shared canonical title_ids preserve state when switching routes.
 */
(function () {
  "use strict";

  const DATA_URL = "/assets/data/doomsday-watch-order.v1.json";

  // Strictly in-memory progress map: title_id -> "to_watch" | "watched" | "skipped"
  const itemStates = new Map();
  let dataset = null;
  let activeRouteId = "essential";
  let activeBudgetId = "custom";
  let sessionMinutes = 120;

  function formatMinutes(total) {
    const h = Math.floor(total / 60);
    const m = total % 60;
    if (h === 0) return m + "m";
    if (m === 0) return h + "h";
    return h + "h " + m + "m";
  }

  function getActiveBudget() {
    if (!dataset) return null;
    return dataset.time_budgets.find((b) => b.id === activeBudgetId) || null;
  }

  function getVisibleItems() {
    if (!dataset) return [];
    const budget = getActiveBudget();
    if (budget && budget.id !== "custom" && budget.recommended_title_ids.length > 0) {
      const allowed = new Set(budget.recommended_title_ids);
      return dataset.items.filter((item) => allowed.has(item.title_id));
    }
    return dataset.items.filter((item) => item.routes.includes(activeRouteId));
  }

  function computeSummary(items) {
    let watched = 0;
    let skipped = 0;
    let remainingMin = 0;
    let remainingMax = 0;
    let unresolvedCount = 0;

    for (const item of items) {
      const st = itemStates.get(item.title_id) || "to_watch";
      if (st === "watched") {
        watched += 1;
      } else if (st === "skipped") {
        skipped += 1;
      } else if (item.runtime_status === "verified") {
        remainingMin += item.runtime_minutes;
        remainingMax += item.runtime_minutes;
      } else if (item.runtime_status === "range") {
        remainingMin += item.runtime_min_minutes;
        remainingMax += item.runtime_max_minutes;
      } else {
        // Never coerce unresolved runtimes to 0
        unresolvedCount += 1;
      }
    }

    const activeTotal = items.length - skipped;
    const pct = activeTotal > 0 ? Math.round((watched / activeTotal) * 100) : 0;
    const sessMin = remainingMin > 0 ? Math.ceil(remainingMin / sessionMinutes) : 0;
    const sessMax = remainingMax > 0 ? Math.ceil(remainingMax / sessionMinutes) : 0;

    let remainingLabel = "0m";
    if (remainingMin === 0 && remainingMax === 0) {
      remainingLabel = unresolvedCount > 0 ? "Unresolved only" : "0m";
    } else if (remainingMin === remainingMax) {
      remainingLabel = formatMinutes(remainingMin);
    } else {
      remainingLabel = formatMinutes(remainingMin) + "\u2013" + formatMinutes(remainingMax);
    }

    const sessionsLabel = sessMin === sessMax ? String(sessMin) : sessMin + "\u2013" + sessMax;

    return {
      selected: items.length,
      watched,
      skipped,
      remainingLabel,
      unresolvedCount,
      sessionsLabel,
      pct,
    };
  }

  function updateSummaryUI(items) {
    const s = computeSummary(items);
    const elSelected = document.getElementById("statSelected");
    const elWatched = document.getElementById("statWatched");
    const elRemaining = document.getElementById("statRemaining");
    const elUnresolved = document.getElementById("statUnresolved");
    const elSessions = document.getElementById("statSessions");
    const elProgress = document.getElementById("statProgress");
    const elFill = document.getElementById("progressFill");

    if (elSelected) elSelected.textContent = String(s.selected);
    if (elWatched) elWatched.textContent = String(s.watched);
    if (elRemaining) elRemaining.textContent = s.remainingLabel;
    if (elUnresolved) elUnresolved.textContent = String(s.unresolvedCount);
    if (elSessions) elSessions.textContent = s.sessionsLabel;
    if (elProgress) elProgress.textContent = s.pct + "%";
    if (elFill) elFill.style.width = s.pct + "%";
  }

  function syncCardButtons() {
    const cards = document.querySelectorAll(".title-card[data-title-id]");
    for (const card of cards) {
      const tid = card.getAttribute("data-title-id");
      const st = itemStates.get(tid) || "to_watch";
      card.classList.toggle("state-watched", st === "watched");
      card.classList.toggle("state-skipped", st === "skipped");
      const btns = card.querySelectorAll("button[data-state-action]");
      for (const btn of btns) {
        const isCurrent = btn.getAttribute("data-state-action") === st;
        btn.classList.toggle("is-active", isCurrent);
        btn.setAttribute("aria-pressed", isCurrent ? "true" : "false");
      }
    }
  }

  function renderView() {
    if (!dataset) return;
    const budget = getActiveBudget();
    const isPreset = Boolean(
      budget && budget.id !== "custom" && budget.recommended_title_ids.length > 0
    );
    const allowedSet = isPreset ? new Set(budget.recommended_title_ids) : null;

    // Update route tab active state
    document.querySelectorAll(".route-tab[data-route-id]").forEach((tab) => {
      const isAct = tab.getAttribute("data-route-id") === activeRouteId;
      tab.classList.toggle("is-active", isAct);
      tab.setAttribute("aria-selected", isAct ? "true" : "false");
    });

    // Update budget pill active state
    document.querySelectorAll(".pill-btn[data-budget-id]").forEach((btn) => {
      const isAct = btn.getAttribute("data-budget-id") === activeBudgetId;
      btn.classList.toggle("is-active", isAct);
      btn.setAttribute("aria-pressed", isAct ? "true" : "false");
    });

    const hintEl = document.getElementById("budgetHint");
    if (hintEl && budget) {
      hintEl.textContent = budget.description;
    }

    const presetBanner = document.getElementById("activePresetBanner");
    if (presetBanner) {
      if (isPreset && budget) {
        presetBanner.textContent =
          "Time-budget preset: " + budget.label + " \u2014 " + budget.description;
        presetBanner.classList.remove("hidden");
      } else {
        presetBanner.textContent = "";
        presetBanner.classList.add("hidden");
      }
    }

    // Show active route section (or disney_countdown when weekend preset spans multiple routes)
    const displayRoute = isPreset ? "disney_countdown" : activeRouteId;
    document.querySelectorAll("section[data-static-route]").forEach((sec) => {
      const rId = sec.getAttribute("data-static-route");
      const showSec = rId === displayRoute;
      sec.classList.toggle("is-hidden", !showSec);

      const secHead = sec.querySelector(".route-section-head");
      if (secHead) {
        secHead.classList.toggle("hidden", isPreset);
      }

      if (showSec) {
        sec.querySelectorAll(".title-card[data-title-id]").forEach((card) => {
          const tid = card.getAttribute("data-title-id");
          const visible = !allowedSet || allowedSet.has(tid);
          card.style.display = visible ? "" : "none";
          card.classList.toggle("is-budget-pick", Boolean(allowedSet && allowedSet.has(tid)));
        });
      }
    });

    syncCardButtons();
    updateSummaryUI(getVisibleItems());
  }

  function updateRegionUI(regionId) {
    if (!dataset) return;
    const reg = dataset.regions.find((r) => r.id === regionId) || dataset.regions[0];
    const callout = document.getElementById("regionCallout");
    if (!callout || !reg) return;
    callout.classList.toggle("is-unverified", !reg.release_verified);
    callout.textContent = "";
    const strong = document.createElement("strong");
    strong.textContent = reg.label + ": ";
    callout.appendChild(strong);
    callout.appendChild(
      document.createTextNode(
        reg.theatrical_release + " \u2014 " + reg.note + " " + reg.streaming_status
      )
    );
  }

  function wireEvents() {
    document.addEventListener("click", (ev) => {
      const target = ev.target;
      if (!(target instanceof Element)) return;

      const routeTab = target.closest(".route-tab[data-route-id]");
      if (routeTab) {
        activeRouteId = routeTab.getAttribute("data-route-id") || "essential";
        activeBudgetId = "custom";
        renderView();
        return;
      }

      const budgetBtn = target.closest(".pill-btn[data-budget-id]");
      if (budgetBtn) {
        activeBudgetId = budgetBtn.getAttribute("data-budget-id") || "custom";
        renderView();
        return;
      }

      const stateBtn = target.closest("button[data-state-action][data-title-id]");
      if (stateBtn) {
        const tid = stateBtn.getAttribute("data-title-id");
        const nextState = stateBtn.getAttribute("data-state-action");
        if (tid && nextState) {
          itemStates.set(tid, nextState);
          syncCardButtons();
          updateSummaryUI(getVisibleItems());
        }
        return;
      }

      if (target.closest("#resetProgressBtn")) {
        itemStates.clear();
        activeBudgetId = "custom";
        renderView();
      }
    });

    const routeTabsList = document.querySelector('.route-tabs[role="tablist"]');
    if (routeTabsList) {
      routeTabsList.addEventListener("keydown", (ev) => {
        if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
        const tabs = Array.from(routeTabsList.querySelectorAll(".route-tab[data-route-id]"));
        const idx = tabs.indexOf(document.activeElement);
        if (idx === -1) return;
        ev.preventDefault();
        const nextIdx =
          ev.key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
        const nextTab = tabs[nextIdx];
        activeRouteId = nextTab.getAttribute("data-route-id") || "essential";
        activeBudgetId = "custom";
        renderView();
        nextTab.focus();
      });
    }

    const regionSelect = document.getElementById("regionSelect");
    if (regionSelect) {
      regionSelect.addEventListener("change", (ev) => {
        updateRegionUI(ev.target.value);
      });
    }

    const sessionInput = document.getElementById("sessionMinutes");
    if (sessionInput) {
      sessionInput.addEventListener("input", (ev) => {
        const parsed = parseInt(ev.target.value, 10);
        if (!Number.isNaN(parsed) && parsed >= 30 && parsed <= 360) {
          sessionMinutes = parsed;
          updateSummaryUI(getVisibleItems());
        }
      });
    }
  }

  async function init() {
    try {
      const resp = await fetch(DATA_URL, { cache: "no-store" });
      if (!resp.ok) return;
      dataset = await resp.json();
      for (const item of dataset.items) {
        itemStates.set(item.title_id, "to_watch");
      }
      sessionMinutes = dataset.default_session_minutes || 120;
      document.body.classList.add("js-enhanced");
      wireEvents();
      updateRegionUI("us");
      renderView();
    } catch (_err) {
      // Static HTML fallback remains fully usable if fetch fails
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
