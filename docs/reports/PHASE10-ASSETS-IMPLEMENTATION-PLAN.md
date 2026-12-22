# Phase 10 Implementation Record: Avengers Doomsday Editorial Assets

> **Status:** Implemented and tested in the repository. Merged to `main` through PRs #43 and #44. Not deployed or publicly published.
> **Feature merge commits:** Asset A `41c9092`; Asset B `afeecdb`.
> **Scope:** Two evidence-backed editorial tools for the Avengers Doomsday content experience.

---

## 1. Delivery summary

Phase 10 delivered two interactive, progressive-enhancement editorial assets:

1. **Asset A:** Avengers Doomsday Watch Order Checklist at `/guides/avengers-doomsday-watch-order`.
2. **Asset B:** Avengers Doomsday Cast and Universe Matrix at `/guides/avengers-doomsday-cast-matrix`.

Both features are implemented in the existing Python application and use versioned JSON data, server-rendered HTML, CSS and vanilla JavaScript. They do not require a new runtime framework or a paid API call.

The assets were merged separately. PR #43 was merged first. PR #44 was then updated against the new main branch to resolve overlapping route registration changes. The integrated branch preserved both routes and added a dual-route coexistence test before PR #44 was merged.

## 2. Asset A: Watch Order Checklist

**Route:** `/guides/avengers-doomsday-watch-order`

### Delivered behaviour

- Three viewing routes: Essential, Multiverse and Teams, and Official Disney+ Countdown.
- Sixteen canonical entries across the available routes.
- Shared in-memory To Watch, Watched and Skip states keyed by canonical title ID.
- Viewing time presets for One Evening, One Day, Weekend and Custom.
- Unresolved runtimes remain unknown and are excluded from arithmetic totals rather than treated as zero.
- Territory selector distinguishes verified release dates from unverified territory information. Pakistan remains explicitly unverified.
- Spoiler context is disclosed progressively.
- Static HTML fallback remains available when JavaScript is disabled.
- No account, cookies, analytics, localStorage or sessionStorage persistence.

### Implementation files

- `src/avengers/web/data/doomsday-watch-order.v1.json`
- `src/avengers/content/watch_order.py`
- `src/avengers/web/editorial-watch-order.css`
- `src/avengers/web/watch-order.js`
- `src/avengers/api/server.py`
- `tests/test_asset_a_watch_order.py`

## 3. Asset B: Cast and Universe Matrix

**Route:** `/guides/avengers-doomsday-cast-matrix`

### Delivered behaviour

- Versioned dataset containing 34 compiled records.
- Actor confirmation, character identity, team affiliation and universe classification are represented as separate fields.
- Search across actor, character, aliases and team.
- Independent filters for team, franchise or continuity, actor confirmation and character identity status.
- Source drawers show supporting URLs, publication dates, access dates and claim-support notes.
- Unresolved secondary-reported items are isolated from the confirmed dataset and hidden by default.
- Numbered Earth designations remain null unless supported by an official source.
- Responsive desktop table and mobile card presentation.
- Static HTML fallback remains available when JavaScript is disabled.
- No account, cookies, analytics or browser persistence.

The official studio final cast total was not published in the source review. The dataset records the evidence available at implementation time and does not present a compiled count as an official studio total. Iman Vellani's appearance was reported as spokesperson-confirmed, while the extent of her role remained unannounced.

### Implementation files

- `src/avengers/web/data/doomsday-cast-matrix.v1.json`
- `src/avengers/content/cast_matrix.py`
- `src/avengers/web/editorial-cast-matrix.css`
- `src/avengers/web/cast-matrix.js`
- `src/avengers/api/server.py`
- `tests/test_asset_b_cast_matrix.py`

## 4. Verification record

The integrated implementation branch was checked after both assets were brought together:

- Python compilation passed.
- Ruff formatting check and lint passed.
- Mypy strict type checking passed across 43 source files.
- Secret-pattern hygiene scan passed.
- Pytest: 44 passed, 2 skipped, 46 total.
- The two skipped tests are opt-in live Gemini network tests.
- Playwright QA covered both asset routes and the home route at desktop width 1280px and mobile width 393px.
- No-JavaScript fallback was checked.
- Browser checks reported no horizontal overflow or console/network errors.
- GitHub Actions CI passed on the updated PR #44 before merge.

The feature implementation was verified before merge. The merge commits preserve the tested implementation. Do not interpret these checks as production deployment verification.

## 5. Governance, privacy and cost

- Actual paid API expenditure for this implementation: **$0.00**.
- No paid API provider was enabled for asset implementation.
- No analytics, cookies, account system or persistent user tracking was introduced.
- No licensed character artwork, film posters or studio logos were added.
- Public deployment and external publishing were not performed.
- Pakistan release information remains unverified.
- Unresolved runtimes remain unverified.
- Numbered Earth designations are not inferred.
- No Phase 11 work is included in this delivery.

## 6. Pull requests and issue closure

| Work item | Pull request | Merge commit | Issue |
|---|---|---|---|
| Asset A: Watch Order Checklist | [PR #43](https://github.com/zakshub/avengers-assemble/pull/43) | `41c9092` | [#41](https://github.com/zakshub/avengers-assemble/issues/41) |
| Asset B: Cast and Universe Matrix | [PR #44](https://github.com/zakshub/avengers-assemble/pull/44) | `afeecdb` | [#42](https://github.com/zakshub/avengers-assemble/issues/42) |

Issues #41 and #42 were closed as completed after the implementation and integrated QA work.

## 7. Remaining owner decisions

The following are outside the scope of the two assets and must not be marked complete by this report:

- Issue #1: owner sign-off on the project constitution and scope.
- Issue #11: remaining GitHub Projects V2 view configuration action, as described in the project execution record.
- Human review and approval of any public deployment or publishing.
- Verification of Pakistan's local release information when reliable distributor evidence becomes available.

**Phase 10 asset implementation is complete. Production deployment and public publishing remain unapproved and undone.**
