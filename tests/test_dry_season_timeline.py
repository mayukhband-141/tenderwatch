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
    generate_multi_year_simulated_scenes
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
