# Phase 10 Implementation Plan: Asset A (Watch Order) & Asset B (Cast & Universe Matrix)

> **Status:** `Specified` (Implementation Plan Only — Not Built, Not Approved, Not Published, Not Deployed).
> **Branch:** `feat/phase10-marvel-content-drafts` | **Issue:** `#39` | **Draft PR:** `#40`
> **Governance Gate:** No production UI build, public deployment, external publishing, or paid API spend until Human Owner reviews and approves PR `#40` and open governance items (`#1`, `#11`).

---

## 1. Architectural Principles

1. **Zero external runtime dependencies / `$0.00` operational cost:** Both interactive assets will be built as static, progressive-enhancement HTML + CSS + vanilla JS backed by versioned, schema-validated JSON datasets (reusing the CSP-strict, zero-framework patterns established in `src/avengers/web/`).
2. **Strict data-provenance separation:** Editorial copy, structured entity records, and source citations live in validated JSON data files so fact-checks and source updates never require editing UI logic.
3. **Fail-closed honesty in UI:**
   - Unresolved runtimes are **never** coerced to `0`; they are excluded from arithmetic totals and displayed with an explicit count (`excluding N titles with unverified runtime`).
   - Territory release dates are always labeled by region; unverified territories (including Pakistan) display *"Unverified — check local cinema listing"*.
   - Numbered Earth designations (`numbered_earth_designation`) default to `null` and render only when backed by an explicit official citation.
4. **Mobile-first ergonomics:** Single-column stacked cards below `768px`, minimum `44px × 44px` touch targets, sticky compact status bar, zero horizontal page overflow, and full static HTML fallback when JavaScript is disabled.

---

## 2. Asset A: Avengers: Doomsday Watch Order (Interactive Checklist)

### 2.1 User Experience & Controls
- **Route selector:** `Essential (4 items)` | `Multiverse & Teams (7 optional items)` | `Disney+ Countdown (15 curated items)`.
- **Tri-state item control:** `to_watch` (default) | `watched` | `skipped` — keyed by canonical `title_id` so switching routes never wipes user progress on shared titles.
- **Time-budget quick presets:** `One Evening` (`<= 200 min`) | `One Day` | `Weekend` | `Custom`.
- **Spoiler-conscious disclosure:** Spoiler-light by default; each title's *"Why it matters for Doomsday"* and post-credits notes sit inside an accessible `<details>` disclosure toggle.
- **Region selector:** `US (18 Dec 2026)` | `UK (16 Dec 2026)` | `New Zealand (17 Dec 2026)` | `Pakistan (Unverified — Check Local Cinema)` | `Other`.
- **Dynamic summary bar:** Selected count, watched count, verified remaining viewing time (`hr min`), unresolved-runtime exclusion notice, estimated sessions (`ceil(remaining_minutes / session_length_minutes)`), and personal completion percentage (explicitly labeled *"Personal checklist progress"*, never a readiness score).

### 2.2 Separated Data Model (`WatchOrderItem`)

```json
{
  "title_id": "mcu_avengers_endgame_2019",
  "title": "Avengers: Endgame",
  "release_year": 2019,
  "media_type": "film",
  "routes": ["essential", "disney_countdown"],
  "route_priority": "essential",
  "runtime_minutes": 181,
  "runtime_min_minutes": 181,
  "runtime_max_minutes": 181,
  "runtime_status": "verified",
  "alternate_cut_note": "Avengers: Endgame Encore is streaming on Disney+ with brief bonus footage; exact Encore runtime unverified.",
  "spoiler_light_summary": "Concludes the Infinity Saga and launches Loki's branched timeline.",
  "spoiler_context": "Hidden behind explicit reveal toggle.",
  "sources": [
    {
      "label": "Disney+ Countdown to Doomsday",
      "url": "https://www.disneyplus.com/explore/articles/countdown-to-avengers-doomsday",
      "published_date": "2026-11-25",
      "accessed_date": "2026-12-15",
      "source_tier": "official_primary"
    }
  ]
}
```

### 2.3 Privacy & Storage Gate
- Default mode: stateless in-memory session state.
- Optional `localStorage` persistence (`avengers_doomsday_watchlist_v1`) enabled **only** if owner checks the privacy approval box on PR `#40`. Zero cookies, zero analytics beacons, zero account sign-in.

---

## 3. Asset B: Avengers: Doomsday Cast & Universe Matrix

### 3.1 User Experience & Controls
- **Live search:** Matches `actor_name`, `character_name`, `aliases`, and `team_affiliation`.
- **Independent facet filters:**
  - `Team Affiliation` (`The Avengers`, `The Fantastic Four`, `The X-Men`, `The New Avengers`, `Wakanda`, `Talokan`, `Central Antagonist`, `Other Returning Allies`)
  - `Franchise Association` (`MCU`, `Fantastic Four film continuity`, `2000s X-Men film continuity`, `Cross-franchise / Unconfirmed`)
  - `Confirmation Status` (`official_primary`, `official_spokesperson_confirmed`, `secondary_reported` — rumours excluded from default dataset)
  - `Character Identity` toggle (`Named official` | `Role extent unannounced` | `Show unresolved/unnamed groups separately`)
- **Source attribution drawer:** Clicking any row opens an inline accessible drawer showing exact source URL(s), publication date, access date (`2026-12-15`), and the specific claim supported (actor inclusion vs. role name vs. franchise context).
- **Mobile layout:** Responsive card list on `< 768px` (Actor + Character header, compact team/franchise/confirmation badges, expandable source drawer); structured filterable table on `>= 768px`.

### 3.2 Separated Data Model (`CastMatrixRecord`)

Cast confirmation, character identification, and universe classification are **strictly independent fields** — never collapsed into one boolean:

```json
{
  "record_id": "cast_iman_vellani",
  "actor_name": "Iman Vellani",
  "actor_confirmation": {
    "status": "official_spokesperson_confirmed",
    "confirmed_date": "2026-12-10",
    "evidence_note": "Director chair reveal in Countdown Podcast finale (10 Dec 2026); confirmed by Disney spokesperson to CBC News (11 Dec 2026)."
  },
  "character_identity": {
    "status": "role_extent_unannounced",
    "character_name": "Kamala Khan / Ms. Marvel",
    "aliases": ["Ms. Marvel"],
    "identity_note": "Prior MCU role; extent of appearance in Doomsday not yet announced and not shown in trailers."
  },
  "team_affiliation": "Other Returning Allies",
  "universe_classification": {
    "franchise_association": "mcu",
    "franchise_label": "MCU",
    "numbered_earth_designation": null,
    "numbered_earth_source": null
  },
  "sources": [
    {
      "label": "CBC News — Disney Spokesperson Confirmation",
      "url": "https://www.cbc.ca/news/entertainment/iman-vellani-avengers-doomsday-9.7456463",
      "published_date": "2026-12-11",
      "accessed_date": "2026-12-15",
      "supports": ["actor_confirmation", "role_extent_unannounced"]
    }
  ]
}
```

### 3.3 Unresolved & Excluded Records Policy
- Unresolved secondary-only listings (e.g., *Latverian / Haazareth Witches*, secondary cast counts above 34) live in a separate `unresolved_items[]` array and render only when the user explicitly toggles *"View unresolved / secondary-reported items"*.
- Fan theories (e.g., Tony Stark / Doctor Doom speculation) are never stored in `confirmed_cast[]`.

---

## 4. Verification & Testing Plan (When Owner Authorizes Implementation)

1. **Schema & Data Integrity Tests (`pytest`):**
   - Assert every `WatchOrderItem` and `CastMatrixRecord` has `>= 1` source with valid `https://` URL, `accessed_date`, and `source_tier`.
   - Assert `runtime_status == "unresolved"` items are excluded from remaining-time totals (never treated as `0`).
   - Assert `numbered_earth_designation` is `null` unless `numbered_earth_source` is non-empty.
   - Assert no rumour or fan theory appears in `confirmed_cast[]`.
   - Assert Pakistan release date is never hardcoded unless backed by an approved local distributor citation.
2. **UI & Accessibility Verification:**
   - Local `127.0.0.1` preview tested on mobile (`393px`) and desktop (`1280px`) viewports (zero console errors, zero CSP violations, `>= 44px` touch targets, static no-JS fallback verified).
3. **Repository Gates:**
   - Full `ruff format --check`, `ruff check`, `mypy --strict`, secret-pattern hygiene scan, and complete `pytest` suite.

---

## 5. Implementation Sequence (Pending Owner Approval)

1. **Gate 0 (Now):** Owner reviews and approves PR `#40` editorial drafts and confirms open owner decisions (target English locale, Pakistan release verification requirement, `localStorage` privacy approval, artwork policy, and open governance issues `#1` & `#11`).
2. **Task A (After approval):** Build Asset A (`WatchOrder` JSON dataset + progressive-enhancement UI + automated schema/calculation tests) in a dedicated PR.
3. **Task B (After approval):** Build Asset B (`CastMatrix` JSON dataset + filterable UI + source drawer + automated provenance tests) in a dedicated PR.
4. **Gate 1 (Before any public launch):** Final human review, licensing check, and explicit publishing authorization.
