"""Asset A: Avengers: Doomsday Watch Order Checklist — dataset validator, calculator & SSR HTML.

Design & governance invariants:
- In-memory progress only (no localStorage, cookies, analytics, or remote persistence).
- Unknown/unresolved runtimes are NEVER treated as zero or included in arithmetic sums.
- Pakistan theatrical release date stays explicitly unverified unless sourced authoritatively.
- Full static HTML fallback renders every route, verified runtime, territory release table,
  and accessible <details> spoiler disclosure cleanly with JavaScript disabled.
"""

from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

from avengers.errors import ValidationError

_DATA_FILE = Path(__file__).resolve().parents[1] / "web" / "data" / "doomsday-watch-order.v1.json"
VALID_ITEM_STATES = frozenset({"to_watch", "watched", "skipped"})
VALID_RUNTIME_STATUSES = frozenset({"verified", "range", "unresolved"})


def load_watch_order_dataset(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the versioned Watch Order JSON dataset."""
    target = path or _DATA_FILE
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValidationError("Watch order dataset must be a JSON object")
    validate_watch_order_dataset(data)
    return data


def validate_watch_order_dataset(data: dict[str, Any]) -> None:
    """Validate schema, runtime integrity, territory honesty, and source provenance."""
    for req in ("schema_version", "title", "last_reviewed", "regions", "routes", "items"):
        if req not in data:
            raise ValidationError(f"Watch order dataset missing required key '{req}'")

    if data.get("storage_policy") != "in_memory_only":
        raise ValidationError("Watch order storage_policy must be 'in_memory_only'")

    route_ids = {str(r["id"]) for r in data["routes"]}
    for required_route in ("essential", "multiverse_teams", "disney_countdown"):
        if required_route not in route_ids:
            raise ValidationError(f"Missing required route '{required_route}'")

    region_map = {str(r["id"]): r for r in data["regions"]}
    for required_region in ("us", "uk", "nz", "pk", "other"):
        if required_region not in region_map:
            raise ValidationError(f"Missing required region '{required_region}'")

    pk = region_map["pk"]
    if pk.get("release_verified") is True and not pk.get("source_url"):
        raise ValidationError("Pakistan release cannot be marked verified without an official URL")

    seen_ids: set[str] = set()
    for item in data["items"]:
        tid = str(item.get("title_id", "")).strip()
        if not tid or tid in seen_ids:
            raise ValidationError(f"Duplicate or empty title_id: '{tid}'")
        seen_ids.add(tid)

        rstatus = str(item.get("runtime_status", ""))
        if rstatus not in VALID_RUNTIME_STATUSES:
            raise ValidationError(f"Invalid runtime_status '{rstatus}' on '{tid}'")

        if rstatus == "verified":
            mins = item.get("runtime_minutes")
            if isinstance(mins, bool) or not isinstance(mins, int) or mins <= 0:
                raise ValidationError(f"Verified item '{tid}' must have positive int runtime")
        elif rstatus == "range":
            rmin = item.get("runtime_min_minutes")
            rmax = item.get("runtime_max_minutes")
            if (
                isinstance(rmin, bool)
                or isinstance(rmax, bool)
                or not isinstance(rmin, int)
                or not isinstance(rmax, int)
                or rmin <= 0
                or rmax < rmin
            ):
                raise ValidationError(f"Ranged item '{tid}' must have valid positive min/max")
        else:  # unresolved
            if item.get("runtime_minutes") not in (None,):
                raise ValidationError(
                    f"Unresolved item '{tid}' must have runtime_minutes=null (never 0)"
                )

        item_routes = item.get("routes", [])
        if not item_routes or not all(r in route_ids for r in item_routes):
            raise ValidationError(f"Item '{tid}' references unknown or empty routes")

        sources = item.get("sources", [])
        if not sources:
            raise ValidationError(f"Item '{tid}' must cite at least one source")
        for src in sources:
            url = str(src.get("url", ""))
            if not url.startswith("https://"):
                raise ValidationError(f"Item '{tid}' source URL must use https://")
            if not src.get("accessed_date"):
                raise ValidationError(f"Item '{tid}' source missing accessed_date")


def format_minutes(minutes: int) -> str:
    """Format integer minutes as readable hours and minutes."""
    hours, rem = divmod(minutes, 60)
    if hours == 0:
        return f"{rem}m"
    if rem == 0:
        return f"{hours}h"
    return f"{hours}h {rem}m"


def format_item_runtime(item: dict[str, Any]) -> str:
    """Return human-readable runtime label honoring verified, ranged, and unresolved states."""
    status = str(item["runtime_status"])
    if status == "verified":
        mins = int(item["runtime_minutes"])
        return f"{format_minutes(mins)} ({mins} min)"
    if status == "range":
        rmin = int(item["runtime_min_minutes"])
        rmax = int(item["runtime_max_minutes"])
        return f"{format_minutes(rmin)}–{format_minutes(rmax)} ({rmin}–{rmax} min)"
    return "Runtime unresolved"


def calculate_route_summary(
    data: dict[str, Any],
    route_id: str,
    item_states: dict[str, str] | None = None,
    *,
    session_minutes: int = 120,
    allowed_title_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Compute exact remaining verified runtime, unresolved count, sessions, and progress.

    Rules:
    - Unknown/unresolved runtimes are NEVER treated as zero or added to arithmetic totals.
    - Skipped items are excluded from remaining runtime and NOT counted as watched.
    """
    if session_minutes <= 0:
        raise ValidationError("session_minutes must be positive")
    states = item_states or {}

    selected_items = [
        item
        for item in data["items"]
        if route_id in item["routes"]
        and (allowed_title_ids is None or item["title_id"] in allowed_title_ids)
    ]

    watched_count = 0
    skipped_count = 0
    to_watch_count = 0
    remaining_min = 0
    remaining_max = 0
    unresolved_remaining_count = 0

    for item in selected_items:
        tid = str(item["title_id"])
        state = states.get(tid, "to_watch")
        if state not in VALID_ITEM_STATES:
            raise ValidationError(f"Invalid item state '{state}' for '{tid}'")
        if state == "watched":
            watched_count += 1
        elif state == "skipped":
            skipped_count += 1
        else:
            to_watch_count += 1
            rstatus = str(item["runtime_status"])
            if rstatus == "verified":
                mins = int(item["runtime_minutes"])
                remaining_min += mins
                remaining_max += mins
            elif rstatus == "range":
                remaining_min += int(item["runtime_min_minutes"])
                remaining_max += int(item["runtime_max_minutes"])
            else:
                unresolved_remaining_count += 1

    active_total = len(selected_items) - skipped_count
    completion_pct = round((watched_count / active_total) * 100) if active_total > 0 else 0
    sessions_min = math.ceil(remaining_min / session_minutes) if remaining_min > 0 else 0
    sessions_max = math.ceil(remaining_max / session_minutes) if remaining_max > 0 else 0

    if remaining_min == 0 and remaining_max == 0:
        remaining_label = "0m" if unresolved_remaining_count == 0 else "Unresolved only"
    elif remaining_min == remaining_max:
        remaining_label = format_minutes(remaining_min)
    else:
        remaining_label = f"{format_minutes(remaining_min)}–{format_minutes(remaining_max)}"

    return {
        "route_id": route_id,
        "selected_count": len(selected_items),
        "watched_count": watched_count,
        "skipped_count": skipped_count,
        "to_watch_count": to_watch_count,
        "verified_remaining_min": remaining_min,
        "verified_remaining_max": remaining_max,
        "remaining_label": remaining_label,
        "unresolved_remaining_count": unresolved_remaining_count,
        "session_minutes": session_minutes,
        "estimated_sessions_min": sessions_min,
        "estimated_sessions_max": sessions_max,
        "completion_pct": completion_pct,
    }


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def render_watch_order_html(data: dict[str, Any]) -> str:
    """Render progressive-enhancement editorial HTML (100% usable without JavaScript)."""
    ess_summary = calculate_route_summary(data, "essential")
    route_tabs_html = "\n".join(
        f'<button type="button" class="route-tab{" is-active" if idx == 0 else ""}" '
        f'role="tab" aria-selected="{"true" if idx == 0 else "false"}" '
        f'data-route-id="{_esc(r["id"])}">'
        f'<span class="route-tab-title">{_esc(r["label"])}</span>'
        f'<span class="route-tab-meta">{_esc(r["tagline"])}</span>'
        f"</button>"
        for idx, r in enumerate(data["routes"])
    )

    budget_btns_html = "\n".join(
        f'<button type="button" class="pill-btn{" is-active" if b["id"] == "custom" else ""}" '
        f'aria-pressed="{"true" if b["id"] == "custom" else "false"}" '
        f'data-budget-id="{_esc(b["id"])}">{_esc(b["label"])}</button>'
        for b in data["time_budgets"]
    )

    region_opts_html = "\n".join(
        f'<option value="{_esc(reg["id"])}">{_esc(reg["label"])} — '
        f"{_esc(reg['theatrical_release'])}</option>"
        for reg in data["regions"]
    )

    region_table_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{_esc(reg['label'])}</strong></td>"
        f'<td><span class="badge '
        f'{"badge-verified" if reg["release_verified"] else "badge-unresolved"}">'
        f"{_esc(reg['theatrical_release'])}</span></td>"
        f"<td>{_esc(reg['streaming_status'])}</td>"
        f"<td>{_esc(reg['note'])}</td>"
        f"</tr>"
        for reg in data["regions"]
    )

    # Static fallback renders all 3 routes in semantic sections; JS enhances seamlessly
    static_route_sections: list[str] = []
    for route in data["routes"]:
        rid = str(route["id"])
        r_items = [it for it in data["items"] if rid in it["routes"]]
        r_sum = calculate_route_summary(data, rid)
        cards: list[str] = []
        for idx, item in enumerate(r_items, start=1):
            tid = _esc(item["title_id"])
            title_esc = _esc(item["title"])
            routes_attr = _esc(",".join(item["routes"]))
            rt_label = _esc(format_item_runtime(item))
            rt_cls = (
                "badge-unresolved" if item["runtime_status"] == "unresolved" else "badge-runtime"
            )
            sources_html = " · ".join(
                f'<a href="{_esc(s["url"])}" target="_blank" rel="noopener noreferrer">'
                f"{_esc(s['label'])}</a> (accessed {_esc(s['accessed_date'])})"
                for s in item["sources"]
            )
            cards.append(
                f'<li class="title-card" data-title-id="{tid}" data-routes="{routes_attr}">'
                f'<div class="title-card-head">'
                f'<div class="title-card-heading">'
                f'<span class="title-index">{idx:02d}</span>'
                f"<div>"
                f'<h3 class="title-name">{title_esc} '
                f'<span class="title-year">({_esc(item["release_year"])})</span></h3>'
                f'<div class="title-badges">'
                f'<span class="badge badge-tier">{_esc(item["tier_label"])}</span>'
                f'<span class="badge {rt_cls}">{rt_label}</span>'
                f"</div></div></div>"
                f'<div class="state-group" role="group" aria-label="Watch status for {title_esc}">'
                f'<button type="button" class="state-btn is-active" '
                f'data-state-action="to_watch" data-title-id="{tid}" '
                f'aria-pressed="true">To Watch</button>'
                f'<button type="button" class="state-btn" '
                f'data-state-action="watched" data-title-id="{tid}" '
                f'aria-pressed="false">Watched</button>'
                f'<button type="button" class="state-btn" '
                f'data-state-action="skipped" data-title-id="{tid}" '
                f'aria-pressed="false">Skip</button>'
                f"</div></div>"
                f'<p class="title-summary">{_esc(item["spoiler_light_summary"])}</p>'
                f'<p class="runtime-note">{_esc(item["runtime_note"])}</p>'
                f'<details class="spoiler-box">'
                f"<summary>Show spoiler &amp; Doomsday connection</summary>"
                f'<p class="spoiler-text">{_esc(item["spoiler_context"])}</p>'
                f"</details>"
                f'<p class="source-line">Source: {sources_html}</p>'
                f"</li>"
            )
        static_route_sections.append(
            f'<section class="route-section" data-static-route="{_esc(rid)}">'
            f'<div class="route-section-head">'
            f"<h2>{_esc(route['label'])}</h2>"
            f'<p class="route-desc">{_esc(route["description"])}</p>'
            f'<p class="route-static-meta">Verified runtime subtotal: '
            f"<strong>{_esc(r_sum['remaining_label'])}</strong>"
            + (
                f" (excluding <strong>{r_sum['unresolved_remaining_count']}</strong> "
                f"title(s) with unresolved runtime — never treated as zero)"
                if r_sum["unresolved_remaining_count"] > 0
                else ""
            )
            + "</p></div>"
            f'<ol class="checklist-list">{"".join(cards)}</ol>'
            f"</section>"
        )

    def_sess = int(data["default_session_minutes"])
    rem_lbl = _esc(ess_summary["remaining_label"])
    unres_cnt = ess_summary["unresolved_remaining_count"]
    sess_est = ess_summary["estimated_sessions_min"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(data["title"])} | Avengers Assemble Editorial</title>
  <link rel="stylesheet" href="/assets/editorial-watch-order.css" />
  <noscript>
    <style>
      .controls-panel, #summaryBar, .state-group {{ display: none; }}
    </style>
  </noscript>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to watch order checklist</a>

  <header class="editorial-header">
    <div class="container">
      <div class="kicker-row">
        <span class="kicker">Avengers: Doomsday Guide</span>
        <span class="meta-sep" aria-hidden="true">·</span>
        <span class="review-date">Reviewed {_esc(data["last_reviewed"])}</span>
        <span class="status-chip">Internal Review Build · Not Published</span>
      </div>
      <h1>{_esc(data["title"])}</h1>
      <p class="lead">{_esc(data["subtitle"])}</p>
      <div class="quick-answer" role="region" aria-label="Quick answer">
        <strong>Short answer: No, a complete MCU rewatch is not required.</strong>
        Disney&rsquo;s official <em>Avengers: Doomsday</em> and <em>Countdown to Doomsday</em>
        guides explicitly confirm newcomers can jump in without watching every prior title.
        Start with the Essential Route below, or expand by team.
      </div>
    </div>
  </header>

  <main id="main-content" class="container">
    <noscript>
      <div class="noscript-banner">
        <strong>Static Checklist Mode (JavaScript disabled):</strong>
        All three curated routes, verified runtimes, territory release dates, and accessible
        spoiler disclosures are shown below in full. Enable JavaScript for interactive progress
        tracking and dynamic remaining-time calculations (in-memory only; no cookies or storage).
      </div>
    </noscript>

    <section class="controls-panel" id="interactiveControls" aria-label="Checklist controls">
      <div class="control-block">
        <span class="control-label">1. Choose your route</span>
        <div class="route-tabs" role="tablist" aria-label="Watch order routes">
          {route_tabs_html}
        </div>
      </div>

      <div class="controls-grid">
        <div class="control-block">
          <span class="control-label">2. Time budget preset</span>
          <div class="pill-group" role="group" aria-label="Time budget presets">
            {budget_btns_html}
          </div>
          <p id="budgetHint" class="control-hint">
            Browse the full selected route and check off titles at your own pace.
          </p>
        </div>

        <div class="control-block">
          <label class="control-label" for="regionSelect">3. Territory release date</label>
          <select id="regionSelect" class="editorial-select">
            {region_opts_html}
          </select>
          <div id="regionCallout" class="region-callout" aria-live="polite">
            <strong>United States:</strong> 18 December 2026 &mdash; Exclusive theatrical
            release in US cinemas. Disney+ streaming date not yet announced.
          </div>
        </div>

        <div class="control-block">
          <label class="control-label" for="sessionMinutes">4. Session length (minutes)</label>
          <div class="session-row">
            <input
              id="sessionMinutes"
              class="editorial-input"
              type="number"
              min="30"
              max="360"
              step="15"
              value="{def_sess}"
            />
            <button type="button" id="resetProgressBtn" class="btn-outline">Reset progress</button>
          </div>
          <p class="control-hint">
            Progress stays strictly in memory for this tab (no cookies, no localStorage).
          </p>
        </div>
      </div>
    </section>

    <section
      class="summary-bar"
      id="summaryBar"
      aria-label="Personal checklist summary"
      aria-live="polite"
    >
      <div class="summary-stat">
        <span class="stat-label">Selected titles</span>
        <strong id="statSelected" class="stat-value">{ess_summary["selected_count"]}</strong>
      </div>
      <div class="summary-stat">
        <span class="stat-label">Watched</span>
        <strong id="statWatched" class="stat-value">0</strong>
      </div>
      <div class="summary-stat">
        <span class="stat-label">Remaining verified runtime</span>
        <strong id="statRemaining" class="stat-value">{rem_lbl}</strong>
      </div>
      <div class="summary-stat">
        <span class="stat-label">Unresolved runtimes</span>
        <strong id="statUnresolved" class="stat-value">{unres_cnt}</strong>
        <span class="stat-note">Excluded from sums (never 0)</span>
      </div>
      <div class="summary-stat">
        <span class="stat-label">Est. sessions</span>
        <strong id="statSessions" class="stat-value">{sess_est}</strong>
      </div>
      <div class="summary-stat">
        <span class="stat-label">Personal checklist progress</span>
        <strong id="statProgress" class="stat-value">0%</strong>
        <div class="progress-track" aria-hidden="true">
          <div id="progressFill" class="progress-fill"></div>
        </div>
      </div>
    </section>

    <div
      id="activePresetBanner"
      class="preset-banner hidden"
      role="status"
      aria-live="polite"
    ></div>

    <div id="checklistRoot">
      {"".join(static_route_sections)}
    </div>

    <section class="territory-section" aria-labelledby="territory-heading">
      <h2 id="territory-heading">Release dates by territory</h2>
      <p class="section-intro">
        Theatrical opening dates vary by region. Dates are always labeled by territory; unverified
        markets (including Pakistan) are never inferred from US or UK listings.
      </p>
      <div class="table-wrap">
        <table class="editorial-table">
          <thead>
            <tr>
              <th scope="col">Territory</th>
              <th scope="col">Theatrical Release</th>
              <th scope="col">Disney+ Streaming</th>
              <th scope="col">Verification Note</th>
            </tr>
          </thead>
          <tbody>
            {region_table_rows}
          </tbody>
        </table>
      </div>
    </section>

    <footer class="editorial-footer">
      <p>
        <strong>Editorial &amp; privacy disclosure:</strong>
        Checklist progress is kept strictly in browser memory (no cookies, no localStorage,
        no analytics, no account required). Unresolved runtimes are excluded from totals and
        never counted as zero. Internal review draft for Issue #41 &mdash; not published.
      </p>
    </footer>
  </main>

  <script src="/assets/watch-order.js" defer></script>
</body>
</html>
"""
