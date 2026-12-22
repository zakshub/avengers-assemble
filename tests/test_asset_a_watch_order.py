"""Tests for Asset A: Avengers: Doomsday Watch Order Checklist (Issue #41)."""

from __future__ import annotations

import copy
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from avengers.api.server import create_control_plane_server
from avengers.app import AvengersPlatform
from avengers.content.watch_order import (
    calculate_route_summary,
    load_watch_order_dataset,
    render_watch_order_html,
    validate_watch_order_dataset,
)
from avengers.errors import ValidationError


def test_watch_order_dataset_schema_provenance_and_governance() -> None:
    data = load_watch_order_dataset()
    assert data["storage_policy"] == "in_memory_only"

    # Pakistan release must stay explicitly unverified unless an official URL is provided
    regions = {r["id"]: r for r in data["regions"]}
    assert set(regions.keys()) >= {"us", "uk", "nz", "pk", "other"}
    assert regions["pk"]["release_verified"] is False
    assert regions["pk"]["theatrical_release"] == "Unverified"
    assert regions["us"]["theatrical_release"] == "18 December 2026"
    assert regions["uk"]["theatrical_release"] == "16 December 2026"
    assert regions["nz"]["theatrical_release"] == "17 December 2026"

    # Verify unresolved runtime is never 0
    bad = copy.deepcopy(data)
    loki = next(i for i in bad["items"] if i["title_id"] == "mcu_loki_s1_2021")
    loki["runtime_minutes"] = 0
    with pytest.raises(ValidationError):
        validate_watch_order_dataset(bad)


def test_watch_order_runtime_arithmetic_shared_progress_and_skipped_semantics() -> None:
    data = load_watch_order_dataset()

    # Essential route: Infinity War (149) + Endgame (181) = 330 min; Loki S1 & S2 unresolved
    s0 = calculate_route_summary(data, "essential")
    assert s0["selected_count"] == 4
    assert s0["verified_remaining_min"] == 330
    assert s0["verified_remaining_max"] == 330
    assert s0["unresolved_remaining_count"] == 2
    assert s0["remaining_label"] == "5h 30m"
    assert s0["estimated_sessions_min"] == 3  # ceil(330 / 120)

    # Mark Endgame watched and Loki S1 skipped; verify shared progress across disney_countdown
    shared_states = {
        "mcu_avengers_endgame_2019": "watched",
        "mcu_loki_s1_2021": "skipped",
    }
    s_ess = calculate_route_summary(data, "essential", shared_states)
    assert s_ess["watched_count"] == 1
    assert s_ess["skipped_count"] == 1
    assert s_ess["verified_remaining_min"] == 149  # Only Infinity War left
    assert s_ess["unresolved_remaining_count"] == 1  # Only Loki S2 left (Loki S1 skipped)
    # Skipped is NOT counted as watched: 1 watched / (4 - 1 active) = 33%
    assert s_ess["completion_pct"] == 33

    # Switching to disney_countdown preserves shared Endgame watched + Loki S1 skipped state
    s_cd = calculate_route_summary(data, "disney_countdown", shared_states)
    assert s_cd["watched_count"] == 1
    assert s_cd["skipped_count"] == 1

    # Ranged runtimes in Multiverse & Teams route:
    # Doctor Strange (126) + NWH (148) + First Steps (114-115) + Thunderbolts (126-127)
    # + Wakanda Forever (161-162) + Brave New World (118) = 793..796 min, Deadpool unresolved (1)
    s_mt = calculate_route_summary(data, "multiverse_teams")
    assert s_mt["selected_count"] == 7
    assert s_mt["verified_remaining_min"] == 793
    assert s_mt["verified_remaining_max"] == 796
    assert s_mt["unresolved_remaining_count"] == 1


def test_watch_order_http_route_static_fallback_and_no_local_storage(tmp_path: Path) -> None:
    platform = AvengersPlatform(tmp_path / "asset_a.sqlite3")
    platform.bootstrap_owner()
    server = create_control_plane_server(platform, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/guides/avengers-doomsday-watch-order", timeout=5) as r:
            assert r.status == 200
            assert "default-src 'self'" in r.headers.get("Content-Security-Policy", "")
            body = r.read().decode("utf-8")

        # Full static HTML fallback works without JavaScript
        assert "<noscript>" in body
        assert ".controls-panel, #summaryBar, .state-group { display: none; }" in body
        assert 'id="activePresetBanner"' in body
        assert "Avengers: Infinity War" in body
        assert "Loki — Season 1" in body
        assert "Pakistan (Unverified)" in body
        assert "Runtime unresolved" in body
        assert '<details class="spoiler-box">' in body

        with urllib.request.urlopen(f"{base}/assets/watch-order.js", timeout=5) as r_js:
            assert r_js.status == 200
            js_code = r_js.read().decode("utf-8")
        # Strictly in-memory: never calls localStorage or document.cookie
        assert "localStorage." not in js_code
        assert "sessionStorage." not in js_code
        assert "document.cookie" not in js_code

        with urllib.request.urlopen(
            f"{base}/assets/data/doomsday-watch-order.v1.json", timeout=5
        ) as r_json:
            assert r_json.status == 200
            parsed = json.loads(r_json.read().decode("utf-8"))
            assert parsed["asset_id"] == "doomsday-watch-order"

        # Verify SSR matches direct renderer
        assert render_watch_order_html(load_watch_order_dataset()) == body
    finally:
        server.shutdown()
        server.server_close()
        platform.close()
