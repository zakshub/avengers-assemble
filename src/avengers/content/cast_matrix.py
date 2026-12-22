"""Validation, filtering, and SSR HTML rendering for Asset B (Doomsday Cast Matrix)."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from avengers.errors import ValidationError
from avengers.models import require_strict_int

_DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parents[1] / "web" / "data" / "doomsday-cast-matrix.v1.json"
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ALLOWED_CONFIRMED_STATUSES = {
    "official_primary",
    "official_spokesperson_confirmed",
    "secondary_reported",
}
_FORBIDDEN_RUMOUR_STATUSES = {"unverified_rumour", "rumour", "fan_theory", "speculation"}
_ALLOWED_IDENTITY_STATUSES = {
    "named_official",
    "named_secondary",
    "role_extent_unannounced",
    "unknown",
}
_ALLOWED_SOURCE_TIERS = {
    "official_primary",
    "official_spokesperson_via_news",
    "secondary_trade",
}
_ALLOWED_SUPPORTS = {
    "actor_confirmation",
    "character_identity",
    "team_affiliation",
    "franchise_context",
    "role_extent_unannounced",
}
_CONFIRMATION_LABELS = {
    "official_primary": "Official Primary",
    "official_spokesperson_confirmed": "Disney Spokesperson Confirmed",
    "secondary_reported": "Secondary Reported",
}
_IDENTITY_LABELS = {
    "named_official": "Named (Official)",
    "named_secondary": "Named (Secondary)",
    "role_extent_unannounced": "Role Extent Unannounced",
    "unknown": "Identity Unannounced",
}
_SUPPORT_LABELS = {
    "actor_confirmation": "Actor inclusion",
    "character_identity": "Character name",
    "team_affiliation": "Team grouping",
    "franchise_context": "Continuity context",
    "role_extent_unannounced": "Unannounced role extent",
}
_NUMBERED_EARTH_RE = re.compile(r"\bEarth-\d+\b", re.IGNORECASE)


def load_cast_matrix_dataset(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the versioned Avengers: Doomsday cast matrix dataset."""
    target = path or _DEFAULT_DATASET_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValidationError("Cast matrix dataset root must be a JSON object")
    validate_cast_matrix_dataset(raw)
    return raw


def _validate_iso_date(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise ValidationError(f"{field_name} must be an ISO YYYY-MM-DD date string")
    return value


def _validate_https_url(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.startswith("https://"):
        raise ValidationError(f"{field_name} must be an https:// URL")
    return value


def validate_cast_matrix_dataset(dataset: dict[str, Any]) -> None:
    """Enforce separated provenance fields, source dates, and numbered-Earth rules."""
    if dataset.get("schema_version") != "1.0.0":
        raise ValidationError("Unsupported cast matrix schema_version (expected 1.0.0)")
    if dataset.get("asset_id") != "doomsday-cast-matrix":
        raise ValidationError("Invalid cast matrix asset_id")
    if dataset.get("storage_policy") != "in_memory_only":
        raise ValidationError("Cast matrix storage_policy must be 'in_memory_only'")
    _validate_iso_date(dataset.get("last_reviewed"), "last_reviewed")

    audit = dataset.get("cast_count_audit")
    if not isinstance(audit, dict):
        raise ValidationError("cast_count_audit must be an object")
    if audit.get("studio_complete_total_published") is not False:
        raise ValidationError(
            "studio_complete_total_published must remain False without official studio final count"
        )
    verified_total = require_strict_int(
        audit.get("verified_dataset_records"), "verified_dataset_records"
    )
    _validate_iso_date(audit.get("audit_date"), "cast_count_audit.audit_date")
    milestones = audit.get("milestones")
    if not isinstance(milestones, list) or not milestones:
        raise ValidationError("cast_count_audit.milestones must be a non-empty list")
    for idx, milestone in enumerate(milestones):
        if not isinstance(milestone, dict):
            raise ValidationError(f"milestone[{idx}] must be an object")
        _validate_https_url(milestone.get("url"), f"milestone[{idx}].url")
        _validate_iso_date(milestone.get("published_date"), f"milestone[{idx}].published_date")
        _validate_iso_date(milestone.get("accessed_date"), f"milestone[{idx}].accessed_date")
        count = require_strict_int(
            milestone.get("named_cast_count"), f"milestone[{idx}].named_cast_count"
        )
        if count <= 0:
            raise ValidationError(f"milestone[{idx}].named_cast_count must be > 0")

    facets = dataset.get("facets")
    if not isinstance(facets, dict):
        raise ValidationError("facets must be an object")
    valid_teams = {
        str(item["id"])
        for item in facets.get("teams", [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    valid_franchises = {
        str(item["id"])
        for item in facets.get("franchises", [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    if not valid_teams or not valid_franchises:
        raise ValidationError("facets must define non-empty teams and franchises")

    confirmed_cast = dataset.get("confirmed_cast")
    if not isinstance(confirmed_cast, list) or not confirmed_cast:
        raise ValidationError("confirmed_cast must be a non-empty list")
    if len(confirmed_cast) != verified_total:
        raise ValidationError(
            "cast_count_audit.verified_dataset_records must match len(confirmed_cast)"
        )

    seen_ids: set[str] = set()
    seen_orders: set[int] = set()
    vellani_checked = False

    for idx, rec in enumerate(confirmed_cast):
        if not isinstance(rec, dict):
            raise ValidationError(f"confirmed_cast[{idx}] must be an object")
        if "confirmed" in rec:
            raise ValidationError(
                f"confirmed_cast[{idx}] must not collapse provenance into a single 'confirmed' key"
            )
        record_id = rec.get("record_id")
        if not isinstance(record_id, str) or not record_id.strip():
            raise ValidationError(f"confirmed_cast[{idx}].record_id must be a non-empty string")
        if record_id in seen_ids:
            raise ValidationError(f"Duplicate cast record_id: {record_id}")
        seen_ids.add(record_id)

        order = require_strict_int(rec.get("display_order"), f"{record_id}.display_order")
        if order <= 0 or order in seen_orders:
            raise ValidationError(f"Invalid or duplicate display_order for {record_id}")
        seen_orders.add(order)

        actor_name = rec.get("actor_name")
        if not isinstance(actor_name, str) or not actor_name.strip():
            raise ValidationError(f"{record_id}.actor_name must be a non-empty string")

        actor_conf = rec.get("actor_confirmation")
        if not isinstance(actor_conf, dict):
            raise ValidationError(f"{record_id}.actor_confirmation must be a separate object")
        conf_status = actor_conf.get("status")
        if conf_status in _FORBIDDEN_RUMOUR_STATUSES:
            raise ValidationError(
                f"Rumours/speculation are forbidden in confirmed_cast: {record_id}"
            )
        if conf_status not in _ALLOWED_CONFIRMED_STATUSES:
            raise ValidationError(f"Invalid actor_confirmation.status on {record_id}")
        _validate_iso_date(actor_conf.get("confirmed_date"), f"{record_id}.confirmed_date")
        if not isinstance(actor_conf.get("evidence_note"), str) or not actor_conf["evidence_note"]:
            raise ValidationError(f"{record_id}.actor_confirmation.evidence_note required")

        char_ident = rec.get("character_identity")
        if not isinstance(char_ident, dict):
            raise ValidationError(f"{record_id}.character_identity must be a separate object")
        ident_status = char_ident.get("status")
        if ident_status not in _ALLOWED_IDENTITY_STATUSES:
            raise ValidationError(f"Invalid character_identity.status on {record_id}")
        char_name = char_ident.get("character_name")
        if not isinstance(char_name, str) or not char_name.strip():
            raise ValidationError(f"{record_id}.character_identity.character_name required")
        aliases = char_ident.get("aliases")
        if not isinstance(aliases, list) or any(not isinstance(a, str) for a in aliases):
            raise ValidationError(f"{record_id}.character_identity.aliases must be string list")
        if not isinstance(char_ident.get("identity_note"), str) or not char_ident["identity_note"]:
            raise ValidationError(f"{record_id}.character_identity.identity_note required")

        team_aff = rec.get("team_affiliation")
        if not isinstance(team_aff, dict):
            raise ValidationError(f"{record_id}.team_affiliation must be an object")
        if team_aff.get("team_id") not in valid_teams:
            raise ValidationError(f"{record_id}.team_affiliation.team_id not in facets.teams")
        if not isinstance(team_aff.get("team_label"), str) or not team_aff["team_label"].strip():
            raise ValidationError(f"{record_id}.team_affiliation.team_label required")

        universe = rec.get("universe_classification")
        if not isinstance(universe, dict):
            raise ValidationError(f"{record_id}.universe_classification must be a separate object")
        if universe.get("franchise_association") not in valid_franchises:
            raise ValidationError(
                f"{record_id}.universe_classification.franchise_association invalid"
            )
        franchise_label = universe.get("franchise_label")
        if not isinstance(franchise_label, str) or not franchise_label.strip():
            raise ValidationError(f"{record_id}.universe_classification.franchise_label required")

        earth_desig = universe.get("numbered_earth_designation")
        earth_source = universe.get("numbered_earth_source")
        if earth_desig is not None:
            if not isinstance(earth_desig, str) or not earth_desig.strip():
                raise ValidationError(
                    f"{record_id}.numbered_earth_designation must be null or non-empty string"
                )
            if not isinstance(earth_source, dict):
                raise ValidationError(
                    f"{record_id} assigns numbered_earth_designation without official source"
                )
            if earth_source.get("source_tier") != "official_primary":
                raise ValidationError(f"{record_id} numbered_earth_source must be official_primary")
            _validate_https_url(earth_source.get("url"), f"{record_id}.numbered_earth_source.url")
        else:
            if _NUMBERED_EARTH_RE.search(franchise_label):
                raise ValidationError(
                    f"{record_id}.franchise_label must not embed unverified Earth-N designation"
                )

        sources = rec.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValidationError(f"{record_id}.sources must be a non-empty list")
        for s_idx, src in enumerate(sources):
            if not isinstance(src, dict):
                raise ValidationError(f"{record_id}.sources[{s_idx}] must be an object")
            if not isinstance(src.get("label"), str) or not src["label"].strip():
                raise ValidationError(f"{record_id}.sources[{s_idx}].label required")
            _validate_https_url(src.get("url"), f"{record_id}.sources[{s_idx}].url")
            _validate_iso_date(
                src.get("published_date"), f"{record_id}.sources[{s_idx}].published_date"
            )
            _validate_iso_date(
                src.get("accessed_date"), f"{record_id}.sources[{s_idx}].accessed_date"
            )
            if src.get("source_tier") not in _ALLOWED_SOURCE_TIERS:
                raise ValidationError(f"{record_id}.sources[{s_idx}].source_tier invalid")
            supports = src.get("supports")
            if (
                not isinstance(supports, list)
                or not supports
                or any(s not in _ALLOWED_SUPPORTS for s in supports)
            ):
                raise ValidationError(f"{record_id}.sources[{s_idx}].supports invalid")

        if record_id == "cast_iman_vellani":
            vellani_checked = True
            if conf_status != "official_spokesperson_confirmed":
                raise ValidationError(
                    "Iman Vellani must use official_spokesperson_confirmed status"
                )
            if ident_status != "role_extent_unannounced":
                raise ValidationError(
                    "Iman Vellani must keep character_identity.status='role_extent_unannounced'"
                )

    if not vellani_checked:
        raise ValidationError("confirmed_cast must include validated cast_iman_vellani record")

    unresolved = dataset.get("unresolved_items")
    if not isinstance(unresolved, list) or not unresolved:
        raise ValidationError("unresolved_items must be a separate non-empty list")
    for u_idx, item in enumerate(unresolved):
        if not isinstance(item, dict):
            raise ValidationError(f"unresolved_items[{u_idx}] must be an object")
        item_id = item.get("item_id")
        if not isinstance(item_id, str) or not item_id.strip() or item_id in seen_ids:
            raise ValidationError(f"Invalid or colliding unresolved item_id at index {u_idx}")


def build_record_search_blob(record: dict[str, Any]) -> str:
    """Build normalized lowercase search text across actor, character, aliases, team, franchise."""
    char_ident = record["character_identity"]
    aliases = " ".join(str(a) for a in char_ident.get("aliases", []))
    parts = [
        str(record["actor_name"]),
        str(char_ident["character_name"]),
        aliases,
        str(record["team_affiliation"]["team_label"]),
        str(record["universe_classification"]["franchise_label"]),
    ]
    return " ".join(parts).lower()


def filter_cast_records(
    records: list[dict[str, Any]],
    *,
    query: str = "",
    team_id: str = "all",
    franchise_id: str = "all",
    confirmation_status: str = "all",
    identity_status: str = "all",
) -> list[dict[str, Any]]:
    """Filter confirmed cast records by search query and 4 independent provenance facets."""
    tokens = [tok for tok in query.strip().lower().split() if tok]
    matched: list[dict[str, Any]] = []
    for rec in records:
        if team_id != "all" and rec["team_affiliation"]["team_id"] != team_id:
            continue
        if (
            franchise_id != "all"
            and rec["universe_classification"]["franchise_association"] != franchise_id
        ):
            continue
        if confirmation_status != "all" and rec["actor_confirmation"]["status"] != (
            confirmation_status
        ):
            continue
        if identity_status != "all" and rec["character_identity"]["status"] != identity_status:
            continue
        if tokens:
            blob = build_record_search_blob(rec)
            if not all(tok in blob for tok in tokens):
                continue
        matched.append(rec)
    return matched


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _render_cast_row(rec: dict[str, Any]) -> str:
    rec_id = _esc(rec["record_id"])
    order = int(rec["display_order"])
    actor = _esc(rec["actor_name"])
    actor_conf = rec["actor_confirmation"]
    conf_status = str(actor_conf["status"])
    conf_label = _esc(_CONFIRMATION_LABELS.get(conf_status, conf_status))
    conf_badge_cls = "badge-verified" if conf_status == "official_primary" else "badge-spokesperson"

    char_ident = rec["character_identity"]
    ident_status = str(char_ident["status"])
    ident_label = _esc(_IDENTITY_LABELS.get(ident_status, ident_status))
    ident_badge_cls = "badge-tier" if ident_status == "named_official" else "badge-unresolved"
    char_name = _esc(char_ident["character_name"])

    team = rec["team_affiliation"]
    team_id = _esc(team["team_id"])
    team_label = _esc(team["team_label"])

    universe = rec["universe_classification"]
    franchise_id = _esc(universe["franchise_association"])
    franchise_label = _esc(universe["franchise_label"])
    earth_val = universe.get("numbered_earth_designation")
    earth_display = (
        _esc(earth_val)
        if isinstance(earth_val, str) and earth_val
        else "Unassigned (no official Doomsday Earth number)"
    )

    search_blob = _esc(build_record_search_blob(rec))
    sources = rec["sources"]
    src_count = len(sources)
    src_items: list[str] = []
    for src in sources:
        s_label = _esc(src["label"])
        s_url = _esc(src["url"])
        s_pub = _esc(src["published_date"])
        s_acc = _esc(src["accessed_date"])
        supports_html = " ".join(
            f'<span class="claim-chip">{_esc(_SUPPORT_LABELS.get(s, s))}</span>'
            for s in src["supports"]
        )
        src_items.append(
            f'<li class="source-item">'
            f'<a href="{s_url}" target="_blank" rel="noopener noreferrer">{s_label}</a>'
            f'<div class="source-dates">'
            f"<span>Published: <strong>{s_pub}</strong></span>"
            f"<span>Accessed: <strong>{s_acc}</strong></span>"
            f"</div>"
            f'<div class="source-claims">Supports: {supports_html}</div>'
            f"</li>"
        )

    sources_ul = "".join(src_items)
    ev_note = _esc(actor_conf["evidence_note"])
    id_note = _esc(char_ident["identity_note"])

    return (
        f'<tr class="cast-row" data-record-id="{rec_id}" data-team="{team_id}" '
        f'data-franchise="{franchise_id}" data-confirmation="{_esc(conf_status)}" '
        f'data-identity="{_esc(ident_status)}" data-search="{search_blob}">'
        f'<td class="col-num" data-label="#">'
        f'<span class="row-index">{order:02d}</span></td>'
        f'<td class="col-actor" data-label="Actor">'
        f'<strong class="actor-name">{actor}</strong></td>'
        f'<td class="col-character" data-label="Character Identity">'
        f'<div class="character-name">{char_name}</div>'
        f'<span class="badge {ident_badge_cls}">{ident_label}</span>'
        f"</td>"
        f'<td class="col-team" data-label="Team &amp; Continuity">'
        f'<div class="team-name">{team_label}</div>'
        f'<div class="franchise-note">{franchise_label}</div>'
        f"</td>"
        f'<td class="col-status" data-label="Confirmation">'
        f'<span class="badge {conf_badge_cls}">{conf_label}</span>'
        f'<div class="confirmed-date">Verified {_esc(actor_conf["confirmed_date"])}</div>'
        f"</td>"
        f'<td class="col-sources" data-label="Sources &amp; Provenance">'
        f'<details class="source-drawer">'
        f'<summary class="source-summary">'
        f"Sources &amp; claims ({src_count})</summary>"
        f'<div class="source-drawer-body">'
        f'<p class="prov-line"><strong>Actor evidence:</strong> {ev_note}</p>'
        f'<p class="prov-line"><strong>Role note:</strong> {id_note}</p>'
        f'<p class="prov-line"><strong>Numbered Earth:</strong> {earth_display}</p>'
        f'<ul class="source-list">{sources_ul}</ul>'
        f"</div>"
        f"</details>"
        f"</td>"
        f"</tr>"
    )


def render_cast_matrix_html(dataset: dict[str, Any]) -> str:
    """Render progressive-enhancement HTML for Asset B (works with or without JavaScript)."""
    validate_cast_matrix_dataset(dataset)
    title = _esc(dataset["title"])
    subtitle = _esc(dataset["subtitle"])
    reviewed = _esc(dataset["last_reviewed"])
    editorial_note = _esc(dataset["editorial_note"])

    audit = dataset["cast_count_audit"]
    total_records = int(audit["verified_dataset_records"])
    audit_notice = _esc(audit["headline_notice"])
    milestone_cards: list[str] = []
    for m in audit["milestones"]:
        m_count = int(m["named_cast_count"])
        prefix = "+" if m["milestone_id"] == "podcast_chair_spokesperson_vellani" else ""
        milestone_cards.append(
            f'<article class="audit-card">'
            f'<div class="audit-count">{prefix}{m_count}</div>'
            f'<h3 class="audit-title">'
            f'<a href="{_esc(m["url"])}" target="_blank" rel="noopener noreferrer">'
            f"{_esc(m['label'])}</a></h3>"
            f'<p class="audit-dates">Published {_esc(m["published_date"])} '
            f"&middot; Accessed {_esc(m['accessed_date'])}</p>"
            f'<p class="audit-detail">{_esc(m["detail"])}</p>'
            f"</article>"
        )
    milestones_html = "".join(milestone_cards)

    facets = dataset["facets"]
    team_opts = "".join(
        f'<option value="{_esc(t["id"])}">{_esc(t["label"])}</option>' for t in facets["teams"]
    )
    franchise_opts = "".join(
        f'<option value="{_esc(f["id"])}">{_esc(f["label"])}</option>' for f in facets["franchises"]
    )
    conf_opts = "".join(
        f'<option value="{_esc(c["id"])}">{_esc(c["label"])}</option>'
        for c in facets["confirmation_statuses"]
    )
    ident_opts = "".join(
        f'<option value="{_esc(i["id"])}">{_esc(i["label"])}</option>'
        for i in facets["character_identity_statuses"]
    )

    rows_html = "".join(_render_cast_row(rec) for rec in dataset["confirmed_cast"])

    unresolved_items = dataset["unresolved_items"]
    unresolved_cards: list[str] = []
    for item in unresolved_items:
        unresolved_cards.append(
            f'<article class="unresolved-card" data-item-id="{_esc(item["item_id"])}">'
            f'<div class="unresolved-head">'
            f"<h3>{_esc(item['label'])}</h3>"
            f'<span class="badge badge-unresolved">{_esc(item["classification"])}</span>'
            f"</div>"
            f'<p class="unresolved-text"><strong>Evidence status:</strong> '
            f"{_esc(item['evidence_status'])}</p>"
            f'<p class="unresolved-text"><strong>Editorial rule:</strong> '
            f"{_esc(item['editorial_rule'])}</p>"
            f'<p class="unresolved-source">Audit note: {_esc(item["source_note"])}</p>'
            f"</article>"
        )
    unresolved_html = "".join(unresolved_cards)
    unresolved_count = len(unresolved_items)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="stylesheet" href="/assets/editorial-cast-matrix.css">
  <noscript>
    <style>
      .controls-panel {{ display: none !important; }}
    </style>
  </noscript>
</head>
<body>
  <a class="skip-link" href="#mainContent">Skip to cast matrix</a>

  <header class="editorial-header">
    <div class="container">
      <div class="kicker-row">
        <span class="kicker">Marvel Editorial Reference</span>
        <span class="review-date">Sources verified {reviewed}</span>
        <span class="status-chip">Internal Preview &mdash; Not Published</span>
      </div>
      <h1>{title}</h1>
      <p class="lead">{subtitle}</p>
      <div class="quick-answer">
        <strong>Editorial provenance rule:</strong> {editorial_note}
      </div>
      <noscript>
        <div class="noscript-banner">
          <strong>Static reference mode (JavaScript disabled):</strong> All {total_records}
          verified cast records and expandable source drawers remain available below.
          Unresolved and excluded items remain collapsed in a separate appendix at the bottom.
        </div>
      </noscript>
    </div>
  </header>

  <main id="mainContent" class="container">
    <section class="audit-section" aria-labelledby="auditHeading">
      <div class="audit-header">
        <div>
          <h2 id="auditHeading">Source-by-Source Cast Count Audit</h2>
          <p class="audit-lead">{audit_notice}</p>
        </div>
        <div class="audit-pill-box">
          <span class="audit-pill-label">Official Studio Final Total</span>
          <strong class="audit-pill-value">Not Published</strong>
          <span class="audit-pill-sub">{total_records} verified records compiled</span>
        </div>
      </div>
      <div class="audit-grid">
        {milestones_html}
      </div>
    </section>

    <section class="controls-panel" aria-label="Search and filter cast records">
      <div class="search-row">
        <div class="control-block search-block">
          <label class="control-label" for="castSearchInput">
            Search actor, character, alias, team, or continuity
          </label>
          <input
            id="castSearchInput"
            class="editorial-input"
            type="search"
            placeholder="e.g. Iman Vellani, Magneto, First Steps, Talokan..."
            autocomplete="off"
          >
        </div>
        <div class="action-buttons">
          <button type="button" id="resetFiltersBtn" class="btn-outline">
            Reset filters
          </button>
          <button
            type="button"
            id="toggleUnresolvedBtn"
            class="btn-outline"
            aria-expanded="false"
            aria-controls="unresolvedSection"
          >
            Show unresolved items ({unresolved_count})
          </button>
        </div>
      </div>

      <div class="filters-grid">
        <div class="control-block">
          <label class="control-label" for="filterTeam">1. Team Affiliation</label>
          <select id="filterTeam" class="editorial-select">
            <option value="all">All teams ({len(facets["teams"])})</option>
            {team_opts}
          </select>
        </div>

        <div class="control-block">
          <label class="control-label" for="filterFranchise">2. Franchise / Continuity</label>
          <select id="filterFranchise" class="editorial-select">
            <option value="all">All continuities ({len(facets["franchises"])})</option>
            {franchise_opts}
          </select>
        </div>

        <div class="control-block">
          <label class="control-label" for="filterConfirmation">3. Actor Confirmation</label>
          <select id="filterConfirmation" class="editorial-select">
            <option value="all">All verified tiers</option>
            {conf_opts}
          </select>
        </div>

        <div class="control-block">
          <label class="control-label" for="filterIdentity">4. Character Identity Status</label>
          <select id="filterIdentity" class="editorial-select">
            <option value="all">All character identity states</option>
            {ident_opts}
          </select>
        </div>
      </div>
    </section>

    <div class="results-bar" role="status" aria-live="polite">
      <span id="resultsCountText">
        Showing <strong>{total_records}</strong> of <strong>{total_records}</strong>
        verified cast records
      </span>
      <span id="activeFilterNote" class="active-filter-note">
        Rumours and secondary-only counts excluded from default matrix
      </span>
    </div>

    <div id="emptyState" class="empty-state hidden">
      <h2>No verified cast records match those filters</h2>
      <p>
        Try broadening one of the four provenance filters or clearing the search query.
        Unconfirmed rumours and speculative cameos are intentionally excluded from this dataset.
      </p>
      <button type="button" id="emptyResetBtn" class="btn-primary">
        Reset search &amp; filters
      </button>
    </div>

    <section class="matrix-section" aria-label="Verified cast and universe matrix">
      <div class="matrix-wrap" id="matrixTableWrap">
        <table class="cast-table" id="castTable">
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Actor</th>
              <th scope="col">Character Identity</th>
              <th scope="col">Team &amp; Continuity</th>
              <th scope="col">Confirmation</th>
              <th scope="col">Sources &amp; Provenance</th>
            </tr>
          </thead>
          <tbody id="castTableBody">
            {rows_html}
          </tbody>
        </table>
      </div>
    </section>

    <section id="unresolvedSection" class="unresolved-section" aria-labelledby="unresolvedHeading">
      <details id="unresolvedDetails" class="unresolved-details">
        <summary class="unresolved-summary">
          <span id="unresolvedHeading">
            Unresolved, Secondary-Reported &amp; Excluded Context ({unresolved_count} items kept
            outside confirmed matrix)
          </span>
        </summary>
        <div class="unresolved-body">
          <p class="section-intro">
            These claims are documented for editorial transparency and kept strictly outside the
            confirmed cast records above until corroborated by accessible primary Marvel / Disney
            sources.
          </p>
          <div class="unresolved-grid">
            {unresolved_html}
          </div>
        </div>
      </details>
    </section>
  </main>

  <footer class="editorial-footer">
    <div class="container">
      <p>
        <strong>Methodology &amp; Privacy:</strong> Search and facet filtering run strictly in
        volatile browser memory &mdash; zero <code>localStorage</code>, cookies, analytics beacons,
        or external trackers. Text and CSS first; no unlicensed studio artwork, logos, stills, or
        actor portraits are embedded.
      </p>
    </div>
  </footer>

  <script src="/assets/cast-matrix.js" defer></script>
</body>
</html>
"""
