"""
tests/test_dry_season_timeline.py

Unit tests for Phase 6: Multi-Year Timeline & Dry-Season Cloud-Filtered Scrubbing.
Ensures:
1. Dry season (Nov–May) vs Monsoon (Jun–Sep) classification accuracy.
2. Cloud cover gating (<= 15%) and exclusion audit reasoning.
3. Multi-year scene sequencing across T0, T1..Tk, and Tn.
4. SatelliteSTACClient.search_multi_year_timeline integration.
5. FastAPI /api/tenders/{id}/timeline-scenes endpoint correctness.
6. Optical scene quality scoring behavior.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from datetime import date, datetime
from fastapi.testclient import TestClient

from apps.api.main import app
from packages.geo.timeline_filter import (
    is_dry_season,
    get_season_name,
    compute_scene_quality_score,
    filter_and_rank_timeline_scenes,
    generate_multi_year_simulated_scenes,
    bucket_scenes_by_year,
    generate_year_median_composite,
    build_year_wise_timeline_composites,
    fetch_esri_wayback_confirmation
)
from packages.geo.stac_client import SatelliteSTACClient

client = TestClient(app)


def test_is_dry_season_and_season_name():
    """Validates seasonal tagging for Indian / tropical civil infrastructure optical verification."""
    # Dry season months: Nov, Dec, Jan, Feb, Mar, Apr, May
    assert is_dry_season("2022-01-15") is True
    assert get_season_name("2022-01-15") == "dry"

    assert is_dry_season("2022-03-20") is True
    assert get_season_name("2022-03-20") == "dry"

    assert is_dry_season(date(2022, 12, 10)) is True
    assert get_season_name(date(2022, 12, 10)) == "dry"

    assert is_dry_season("2022-05-30") is True
    assert get_season_name("2022-05-30") == "dry"

    # Monsoon months: Jun, Jul, Aug, Sep
    assert is_dry_season("2022-07-15") is False
    assert get_season_name("2022-07-15") == "monsoon"

    assert is_dry_season("2022-08-01") is False
    assert get_season_name("2022-08-01") == "monsoon"

    # Transition month: Oct
    assert is_dry_season("2022-10-15") is False
    assert get_season_name("2022-10-15") == "transition"


def test_cloud_cover_and_dry_season_filtering():
    """Ensures candidate scenes are audited and filtered by cloud and monsoon criteria."""
    scenes = [
        {"scene_id": "S2_1", "acquired_at": "2022-02-10T00:00:00Z", "cloud_cover": 4.5},
        {"scene_id": "S2_2", "acquired_at": "2022-07-15T00:00:00Z", "cloud_cover": 8.0},  # monsoon
        {"scene_id": "S2_3", "acquired_at": "2022-03-12T00:00:00Z", "cloud_cover": 28.5}, # cloudy
        {"scene_id": "S2_4", "acquired_at": "2022-12-05T00:00:00Z", "cloud_cover": 11.0}, # clear dry
    ]

    res = filter_and_rank_timeline_scenes(
        scenes,
        dry_season_only=True,
        max_cloud_cover=15.0
    )

    assert res["total_candidates"] == 4
    assert res["retained_count"] == 2
    assert res["excluded_cloud_count"] == 1
    assert res["excluded_monsoon_count"] == 1

    retained_ids = [s["scene_id"] for s in res["retained_scenes"]]
    assert retained_ids == ["S2_1", "S2_4"]

    # Verify exclusion reason exists on dropped scenes
    cloudy_scene = next(s for s in res["scenes"] if s["scene_id"] == "S2_3")
    assert cloudy_scene["retained_for_audit"] is False
    assert "exceeds max threshold" in cloudy_scene["exclusion_reason"]

    monsoon_scene = next(s for s in res["scenes"] if s["scene_id"] == "S2_2")
    assert monsoon_scene["retained_for_audit"] is False
    assert "Monsoon/wet season" in monsoon_scene["exclusion_reason"]


def test_multi_year_simulated_scenes_generation():
    """Tests deterministic generation of multi-year scenes covering T0, T1..Tk, and Tn."""
    bbox = [71.8, 27.4, 72.0, 27.6]
    work_start = date(2021, 1, 1)
    work_end = date(2023, 12, 31)

    scenes = generate_multi_year_simulated_scenes(
        bbox=bbox,
        work_start=work_start,
        work_end=work_end,
        buffer_years=1
    )

    # Years covered: 2020 (start-1) through 2024 (end+1) = 5 years * 2 scenes/yr = 10 scenes
    assert len(scenes) == 10

    years = set(int(s["acquired_at"][:4]) for s in scenes)
    assert years == {2020, 2021, 2022, 2023, 2024}

    # Verify phase assignments
    before_scenes = [s for s in scenes if s["phase"] == "before"]
    during_scenes = [s for s in scenes if s["phase"] == "during"]
    after_scenes = [s for s in scenes if s["phase"] == "after"]

    assert len(before_scenes) == 2  # 2020 dry + wet
    assert len(during_scenes) == 6  # 2021, 2022, 2023
    assert len(after_scenes) == 2   # 2024


def test_stac_client_multi_year_timeline_integration():
    """Tests SatelliteSTACClient.search_multi_year_timeline end-to-end with filtering."""
    client_stac = SatelliteSTACClient()
    bbox = [71.8, 27.4, 72.0, 27.6]
    work_start = date(2021, 1, 1)
    work_end = date(2022, 12, 31)

    result = client_stac.search_multi_year_timeline(
        bbox=bbox,
        work_start=work_start,
        work_end=work_end,
        dry_season_only=True,
        max_cloud_cover=15.0,
        buffer_years=1
    )

    assert "total_candidates" in result
    assert "retained_scenes" in result
    assert "years_spanned" in result
    assert result["retained_count"] > 0
    # Every retained scene must be dry season and <= 15% cloud
    for s in result["retained_scenes"]:
        assert s["is_dry_season"] is True
        assert s["cloud_cover"] <= 15.0
        assert s["retained_for_audit"] is True


def test_api_timeline_scenes_endpoint():
    """Tests the GET /api/tenders/{tender_id}/timeline-scenes API route."""
    # Fetch list of existing tenders to get a valid tender_id
    tenders_res = client.get("/api/tenders")
    assert tenders_res.status_code == 200
    tenders_data = tenders_res.json()
    assert len(tenders_data) > 0
    tender_id = tenders_data[0]["id"]

    # 1. Strict dry season only
    strict_res = client.get(f"/api/tenders/{tender_id}/timeline-scenes?dry_season_only=true&max_cloud_cover=15.0")
    assert strict_res.status_code == 200
    data_strict = strict_res.json()
    assert data_strict["tender_id"] == tender_id
    assert "contractual_window" in data_strict
    assert "retained_count" in data_strict
    assert "scenes" in data_strict

    # 2. Relaxed dry season (dry_season_only=false) should retain more or equal scenes
    relaxed_res = client.get(f"/api/tenders/{tender_id}/timeline-scenes?dry_season_only=false&max_cloud_cover=80.0")
    assert relaxed_res.status_code == 200
    data_relaxed = relaxed_res.json()
    assert data_relaxed["retained_count"] >= data_strict["retained_count"]


def test_quality_scoring_calculation():
    """Verifies clear dry-season scenes receive strictly higher optical quality scores."""
    score_clear_dry = compute_scene_quality_score(cloud_cover=2.0, is_dry=True, season_name="dry")
    score_cloudy_dry = compute_scene_quality_score(cloud_cover=30.0, is_dry=True, season_name="dry")
    score_clear_monsoon = compute_scene_quality_score(cloud_cover=2.0, is_dry=False, season_name="monsoon")

    assert score_clear_dry > score_cloudy_dry
    assert score_clear_dry > score_clear_monsoon
    assert 0.0 <= score_clear_dry <= 1.0


# ======================================================================
# Task A Tests: Year Bucketing, Missing Year Handling, and Disk Cache Hit
# ======================================================================

def test_year_bucketing():
    """
    Validates that candidate satellite scenes across multiple calendar years
    are grouped into correct discrete year buckets.
    """
    sample_scenes = [
        {"scene_id": "S2_2020_1", "acquired_at": "2020-02-14T00:00:00Z", "cloud_cover": 2.0},
        {"scene_id": "S2_2020_2", "acquired_at": "2020-11-20T00:00:00Z", "cloud_cover": 5.0},
        {"scene_id": "S2_2021_1", "acquired_at": "2021-03-10T00:00:00Z", "cloud_cover": 8.0},
        {"scene_id": "S2_2023_1", "acquired_at": "2023-01-05T00:00:00Z", "cloud_cover": 1.5},
    ]

    buckets = bucket_scenes_by_year(sample_scenes)
    assert 2020 in buckets
    assert 2021 in buckets
    assert 2023 in buckets
    assert 2022 not in buckets

    assert len(buckets[2020]) == 2
    assert len(buckets[2021]) == 1
    assert len(buckets[2023]) == 1
    assert buckets[2020][0]["scene_id"] == "S2_2020_1"


def test_missing_or_cloudy_year_handling():
    """
    Validates graceful handling when a calendar year in the span has:
    1. Zero scenes registered.
    2. All scenes in that year occluded by clouds (> 15%).
    3. All scenes in that year falling in monsoon months (Jun-Sep).
    Must return status='no_clean_scene' with informative message and NOT crash.
    """
    # Case 1: All scenes in 2021 are monsoon/cloudy
    bad_scenes_2021 = [
        {"scene_id": "S2_WET_1", "acquired_at": "2021-07-15T00:00:00Z", "cloud_cover": 4.0},  # monsoon
        {"scene_id": "S2_CLOUD_1", "acquired_at": "2021-01-10T00:00:00Z", "cloud_cover": 45.0}, # cloudy
    ]

    res = generate_year_median_composite(
        year=2021,
        scenes_for_year=bad_scenes_2021,
        dry_season_only=True,
        max_cloud_cover=15.0
    )

    assert res["status"] == "no_clean_scene"
    assert res["clean_scene_count"] == 0
    assert res["message"] == "no clean scene"
    assert res["composite_path"] is None
    assert res["quality_score"] == 0.0

    # Case 2: Multi-year timeline builder with an entirely missing intermediate year (2022)
    scenes_span = [
        {"scene_id": "S2_2020", "acquired_at": "2020-02-10T00:00:00Z", "cloud_cover": 3.0},
        {"scene_id": "S2_2023", "acquired_at": "2023-03-15T00:00:00Z", "cloud_cover": 4.0},
    ]

    full_timeline = build_year_wise_timeline_composites(
        scenes=scenes_span,
        min_year=2020,
        max_year=2023,
        dry_season_only=True,
        max_cloud_cover=15.0
    )

    assert full_timeline["years"] == [2020, 2021, 2022, 2023]
    # 2020 & 2023 should have clean composites
    assert full_timeline["composites"]["2020"]["status"] == "available"
    assert full_timeline["composites"]["2023"]["status"] == "available"
    # 2021 & 2022 were missing/clean scene absent, but handled without error
    assert full_timeline["composites"]["2021"]["status"] == "no_clean_scene"
    assert full_timeline["composites"]["2022"]["status"] == "no_clean_scene"
    assert full_timeline["clean_years_count"] == 2
    assert full_timeline["missing_years_count"] == 2


def test_timeline_composite_cache_hit(tmp_path):
    """
    Validates on-disk caching of dry-season median composites:
    1. First call generates composite and writes to disk.
    2. Second call detects cached file and returns cached=True.
    """
    clean_scenes = [
        {"scene_id": "S2_A", "acquired_at": "2022-01-10T00:00:00Z", "cloud_cover": 2.0},
        {"scene_id": "S2_B", "acquired_at": "2022-02-20T00:00:00Z", "cloud_cover": 5.0},
    ]

    custom_cache = str(tmp_path / "test_composites")

    # Pass 1: Generate fresh composite
    run_1 = generate_year_median_composite(
        year=2022,
        scenes_for_year=clean_scenes,
        lat=25.6,
        lon=85.1,
        project_type="bridge",
        cache_dir=custom_cache,
        force_refresh=False
    )

    assert run_1["status"] == "available"
    assert run_1["cached"] is False
    assert run_1["composite_path"] is not None
    assert os.path.exists(run_1["composite_path"])

    # Pass 2: Second retrieval should result in cache hit
    run_2 = generate_year_median_composite(
        year=2022,
        scenes_for_year=clean_scenes,
        lat=25.6,
        lon=85.1,
        project_type="bridge",
        cache_dir=custom_cache,
        force_refresh=False
    )

    assert run_2["status"] == "available"
    assert run_2["cached"] is True
    assert "cached composite" in run_2["message"]
    assert run_2["composite_path"] == run_1["composite_path"]


def test_api_timeline_composites_and_wayback_endpoints():
    """
    Validates FastAPI endpoints:
    - GET /api/tenders/{id}/timeline-composites
    - GET /api/tenders/{id}/wayback-confirmation
    - GET /api/composites/{filename}
    """
    tenders_res = client.get("/api/tenders")
    assert tenders_res.status_code == 200
    tenders = tenders_res.json()
    assert len(tenders) > 0
    t_id = tenders[0]["id"]

    # 1. Timeline composites endpoint
    comp_res = client.get(f"/api/tenders/{t_id}/timeline-composites?dry_season_only=true")
    assert comp_res.status_code == 200
    comp_data = comp_res.json()
    assert comp_data["tender_id"] == t_id
    assert "years" in comp_data
    assert "composites" in comp_data
    assert len(comp_data["years"]) > 0

    # 2. Wayback confirmation on explicit user action
    wb_res = client.get(f"/api/tenders/{t_id}/wayback-confirmation?year=2022")
    assert wb_res.status_code == 200
    wb_data = wb_res.json()
    assert wb_data["tender_id"] == t_id
    assert wb_data["year"] == 2022
    assert wb_data["explicit_action_logged"] is True
    assert "ground_sample_distance_m" in wb_data

