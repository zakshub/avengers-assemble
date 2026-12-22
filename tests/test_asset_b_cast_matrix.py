"""Schema, provenance, search/filter, and HTTP route tests for Asset B (Issue #42)."""

from __future__ import annotations

import copy
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform
from avengers.content.cast_matrix import (
    filter_cast_records,
    load_cast_matrix_dataset,
    validate_cast_matrix_dataset,
)
from avengers.errors import ValidationError


def test_cast_matrix_schema_provenance_separation_and_governance() -> None:
    dataset = load_cast_matrix_dataset()
    assert dataset["asset_id"] == "doomsday-cast-matrix"
    assert dataset["storage_policy"] == "in_memory_only"

    audit = dataset["cast_count_audit"]
    assert audit["studio_complete_total_published"] is False
    assert audit["verified_dataset_records"] == 34
    assert len(dataset["confirmed_cast"]) == 34

    # Verify milestone counts match re-audited official sources (31 Disney+, 33 Marvel.com, +1)
    by_milestone = {m["milestone_id"]: m["named_cast_count"] for m in audit["milestones"]}
    assert by_milestone == {
        "disney_plus_cast_guide": 31,
        "marvel_com_everything_to_know": 33,
        "podcast_chair_spokesperson_vellani": 1,
    }

    # Every confirmed record keeps confirmation, character identity, and universe separate
    for rec in dataset["confirmed_cast"]:
        assert "confirmed" not in rec
        assert isinstance(rec["actor_confirmation"], dict)
        assert isinstance(rec["character_identity"], dict)
        assert isinstance(rec["universe_classification"], dict)
        assert rec["universe_classification"]["numbered_earth_designation"] is None
        assert rec["universe_classification"]["numbered_earth_source"] is None
        assert len(rec["sources"]) >= 1
        for src in rec["sources"]:
            assert src["url"].startswith("https://")
            assert len(src["published_date"]) == 10
            assert src["accessed_date"] == "2026-12-15"
            assert len(src["supports"]) >= 1

    # Iman Vellani must distinguish spokesperson confirmation from unannounced role extent
    vellani = next(
        rec for rec in dataset["confirmed_cast"] if rec["record_id"] == "cast_iman_vellani"
    )
    assert vellani["actor_confirmation"]["status"] == "official_spokesperson_confirmed"
    assert vellani["character_identity"]["status"] == "role_extent_unannounced"
    assert "extent" in vellani["character_identity"]["identity_note"].lower()

    # Governance rejection 1: claiming studio published an official complete total
    bad_audit = copy.deepcopy(dataset)
    bad_audit["cast_count_audit"]["studio_complete_total_published"] = True
    with pytest.raises(ValidationError, match="studio_complete_total_published"):
        validate_cast_matrix_dataset(bad_audit)

    # Governance rejection 2: assigning numbered Earth without official primary source
    bad_earth = copy.deepcopy(dataset)
    bad_earth["confirmed_cast"][0]["universe_classification"]["numbered_earth_designation"] = (
        "Earth-616"
    )
    with pytest.raises(ValidationError, match="numbered_earth_designation"):
        validate_cast_matrix_dataset(bad_earth)

    # Governance rejection 3: smuggling Earth-828 into franchise_label while designation is null
    smuggled_earth = copy.deepcopy(dataset)
    smuggled_earth["confirmed_cast"][5]["universe_classification"]["franchise_label"] = (
        "Fantastic Four (Earth-828)"
    )
    with pytest.raises(ValidationError, match="Earth-N"):
        validate_cast_matrix_dataset(smuggled_earth)

    # Governance rejection 4: placing unverified rumour inside confirmed_cast
    bad_rumour = copy.deepcopy(dataset)
    bad_rumour["confirmed_cast"][0]["actor_confirmation"]["status"] = "unverified_rumour"
    with pytest.raises(ValidationError, match="Rumours"):
        validate_cast_matrix_dataset(bad_rumour)

    # Governance rejection 5: collapsing Iman Vellani role extent into named_official
    bad_vellani = copy.deepcopy(dataset)
    for rec in bad_vellani["confirmed_cast"]:
        if rec["record_id"] == "cast_iman_vellani":
            rec["character_identity"]["status"] = "named_official"
    with pytest.raises(ValidationError, match="Iman Vellani"):
        validate_cast_matrix_dataset(bad_vellani)


def test_cast_matrix_search_and_independent_facet_filtering() -> None:
    dataset = load_cast_matrix_dataset()
    records = dataset["confirmed_cast"]

    # Default unfiltered returns all 34 verified records
    assert len(filter_cast_records(records)) == 34

    # Search across actor, character, alias, team, and continuity
    assert [r["actor_name"] for r in filter_cast_records(records, query="Iman Vellani")] == [
        "Iman Vellani"
    ]
    assert [r["actor_name"] for r in filter_cast_records(records, query="Magneto")] == [
        "Ian McKellen"
    ]
    assert [r["actor_name"] for r in filter_cast_records(records, query="God of Stories")] == [
        "Tom Hiddleston"
    ]
    assert len(filter_cast_records(records, query="First Steps")) == 4
    assert len(filter_cast_records(records, query="Talokan")) == 3

    # Independent facet filters
    assert len(filter_cast_records(records, team_id="x_men")) == 7
    assert len(filter_cast_records(records, team_id="new_avengers")) == 6
    assert len(filter_cast_records(records, franchise_id="fantastic_four_continuity")) == 4
    assert (
        len(filter_cast_records(records, confirmation_status="official_spokesperson_confirmed"))
        == 1
    )
    assert len(filter_cast_records(records, identity_status="role_extent_unannounced")) == 1

    # Combined filters (Team + Continuity + Query)
    combined = filter_cast_records(
        records,
        query="Deadpool",
        team_id="x_men",
        franchise_id="x_men_continuity",
        confirmation_status="official_primary",
        identity_status="named_official",
    )
    assert [r["actor_name"] for r in combined] == ["Channing Tatum"]

    # Non-matching combination returns empty list cleanly
    empty = filter_cast_records(
        records,
        team_id="fantastic_four",
        confirmation_status="official_spokesperson_confirmed",
    )
    assert empty == []


def test_cast_matrix_http_route_csp_static_fallback_and_zero_storage(tmp_path: Path) -> None:
    db_path = tmp_path / "asset_b_http.sqlite3"
    platform = AvengersPlatform(db_path=db_path)
    server = create_control_plane_server(platform, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(
            f"{base_url}/guides/avengers-doomsday-cast-matrix", timeout=5
        ) as resp:
            assert resp.status == 200
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "default-src 'self'" in csp
            assert "script-src 'self'" in csp
            html_body = resp.read().decode("utf-8")

        # Static SSR contains all 34 rows, source attribution drawers, and noscript fallback
        assert "<noscript>" in html_body
        assert 'id="castTable"' in html_body
        assert html_body.count('class="cast-row"') == 34
        assert "Source-by-Source Cast Count Audit" in html_body
        assert "Not Published" in html_body
        assert "Iman Vellani" in html_body
        assert "Role Extent Unannounced" in html_body
        assert "Published:" in html_body
        assert "Accessed:" in html_body

        # Unresolved section is rendered inside a closed-by-default <details> (no open attr)
        assert '<details id="unresolvedDetails" class="unresolved-details">' in html_body

        with urllib.request.urlopen(
            f"{base_url}/assets/data/doomsday-cast-matrix.v1.json", timeout=5
        ) as data_resp:
            assert data_resp.status == 200
            payload = json.loads(data_resp.read().decode("utf-8"))
            assert payload["asset_id"] == "doomsday-cast-matrix"
            assert len(payload["confirmed_cast"]) == 34

        with urllib.request.urlopen(f"{base_url}/assets/cast-matrix.js", timeout=5) as js_resp:
            assert js_resp.status == 200
            js_code = js_resp.read().decode("utf-8")
            # Strip comments and verify zero persistent storage or cookies in executable JS
            executable_lines = [
                line
                for line in js_code.splitlines()
                if not line.strip().startswith("*") and not line.strip().startswith("/*")
            ]
            exec_js = "\n".join(executable_lines)
            assert "localStorage" not in exec_js
            assert "sessionStorage" not in exec_js
            assert "document.cookie" not in exec_js
    finally:
        server.shutdown()
        server.server_close()
        platform.close()


def test_both_phase10_routes_and_control_center_coexist_cleanly(tmp_path: Path) -> None:
    platform = AvengersPlatform(db_path=tmp_path / "dual_routes.sqlite3")
    server = create_control_plane_server(platform, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        routes_and_markers = [
            (
                "/guides/avengers-doomsday-watch-order",
                "What to Watch Before Avengers: Doomsday",
            ),
            ("/assets/editorial-watch-order.css", "--crimson"),
            ("/assets/watch-order.js", "doomsday-watch-order.v1.json"),
            ("/assets/data/doomsday-watch-order.v1.json", "doomsday-watch-order"),
            ("/guides/avengers-doomsday-cast-matrix", "Source-by-Source Cast Count Audit"),
            ("/assets/editorial-cast-matrix.css", "cast-table"),
            ("/assets/cast-matrix.js", "castSearchInput"),
            ("/assets/data/doomsday-cast-matrix.v1.json", "doomsday-cast-matrix"),
            ("/", "Avengers Assemble"),
            ("/health", "audit_chain_valid"),
        ]
        for route, marker in routes_and_markers:
            with urllib.request.urlopen(f"{base_url}{route}", timeout=5) as resp:
                assert resp.status == 200, f"Route {route} returned {resp.status}"
                body = resp.read().decode("utf-8")
                assert marker in body, f"Expected {marker!r} in {route}"
    finally:
        server.shutdown()
        server.server_close()
        platform.close()
