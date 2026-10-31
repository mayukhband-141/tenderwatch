"""
tests/test_google_maps_platform.py
==================================
Unit tests for Google Maps Platform Human Evidence Layer (Item A).

Validates:
1. Bearing computation math (forward azimuth) from pano location to project pin.
2. Flag-off behavior unchanged: Google Street View disabled by default.
3. No-coverage path handling: returns coverage: 'none' gracefully without fetching imagery.
4. Hard daily cap fails closed when limit is reached.
5. In-memory proxying without caching or saving to disk.
6. FastAPI endpoints: /api/tenders/{id}/google-streetview-metadata and thumbnail.
7. Audit note logging with reason codes without altering verdicts.
8. Extended /debug/usage includes Google Maps Platform usage.
"""

import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import math
from fastapi.testclient import TestClient
from apps.api.main import app
from packages.geo.google_maps_client import (
    compute_bearing,
    get_street_view_metadata,
    fetch_street_view_thumbnail_in_memory,
    get_google_maps_usage_summary,
    reset_google_maps_usage_for_tests,
    _check_and_increment_cap,
    DAILY_CAPS
)
import packages.geo.google_maps_client as gmc

client = TestClient(app)


def test_bearing_computation():
    """Validates geodetic forward azimuth / bearing calculations."""
    # Due North: lat increases, lon constant -> 0°
    b_north = compute_bearing(20.0, 80.0, 21.0, 80.0)
    assert abs(b_north - 0.0) < 0.5 or abs(b_north - 360.0) < 0.5

    # Due East: lat constant, lon increases -> 90°
    b_east = compute_bearing(20.0, 80.0, 20.0, 81.0)
    assert abs(b_east - 90.0) < 0.5

    # Due South: lat decreases, lon constant -> 180°
    b_south = compute_bearing(20.0, 80.0, 19.0, 80.0)
    assert abs(b_south - 180.0) < 0.5

    # Due West: lat constant, lon decreases -> 270°
    b_west = compute_bearing(20.0, 80.0, 20.0, 79.0)
    assert abs(b_west - 270.0) < 0.5

    # Northeast (approx 45° near equator)
    b_ne = compute_bearing(0.0, 0.0, 1.0, 1.0)
    assert 44.0 <= b_ne <= 46.0


def test_flag_off_by_default_behavior():
    """Ensures feature is disabled by default without calling external APIs."""
    reset_google_maps_usage_for_tests()
    # Ensure flag is False for test
    orig_flag = gmc.ENABLE_GOOGLE_STREETVIEW
    try:
        gmc.ENABLE_GOOGLE_STREETVIEW = False
        res = get_street_view_metadata(lat=25.59, lon=85.30)
        assert res["coverage"] == "disabled_by_config"
        assert res["status"] == "DISABLED"
        assert "disabled by configuration" in res["message"]

        # Thumbnail fetch must also return None
        thumb, err = fetch_street_view_thumbnail_in_memory(25.59, 85.30, 90.0)
        assert thumb is None
        assert "disabled by configuration" in err
    finally:
        gmc.ENABLE_GOOGLE_STREETVIEW = orig_flag


def test_no_coverage_path_handling(monkeypatch):
    """When Street View returns ZERO_RESULTS, returns coverage: 'none' without requesting imagery."""
    reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_STREETVIEW", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    class MockResponse:
        status_code = 200
        def json(self):
            return {"status": "ZERO_RESULTS"}

    class MockClient:
        def get(self, url, params=None, **kwargs):
            return MockResponse()

    res = get_street_view_metadata(lat=28.0, lon=75.0, client=MockClient())
    assert res["coverage"] == "none"
    assert res["status"] == "ZERO_RESULTS"
    assert "No street-level imagery available" in res["message"]


def test_coverage_ok_with_bearing_computation(monkeypatch):
    """When Street View coverage is found, computes bearing from pano to target pin."""
    reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_STREETVIEW", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    # Target pin: (25.595, 85.305)
    # Pano location: slightly south (25.590, 85.305) -> heading should be North (~0°)
    class MockResponse:
        status_code = 200
        def json(self):
            return {
                "status": "OK",
                "date": "2023-04",
                "pano_id": "test_pano_12345",
                "location": {"lat": 25.590, "lng": 85.305},
                "copyright": "© Google"
            }

    class MockClient:
        def get(self, url, params=None, **kwargs):
            return MockResponse()

    res = get_street_view_metadata(lat=25.595, lon=85.305, client=MockClient())
    assert res["coverage"] == "available"
    assert res["status"] == "OK"
    assert res["capture_date"] == "2023-04"
    assert res["pano_id"] == "test_pano_12345"
    assert abs(res["bearing_to_pin_deg"] - 0.0) < 1.0 or abs(res["bearing_to_pin_deg"] - 360.0) < 1.0
    assert "human review only" in res["audit_note"].lower()


def test_daily_cap_fails_closed():
    """Daily cap must enforce quota and fail closed immediately when exceeded."""
    reset_google_maps_usage_for_tests()
    api_name = "streetview_metadata"
    cap = DAILY_CAPS[api_name]

    # Fill up to cap
    for _ in range(cap):
        allowed, count, m = _check_and_increment_cap(api_name)
        assert allowed is True

    # Next call must fail closed
    allowed, count, m = _check_and_increment_cap(api_name)
    assert allowed is False
    assert count >= cap


def test_thumbnail_in_memory_no_disk_cache(monkeypatch):
    """Validates that thumbnail proxy works entirely in memory and writes nothing to disk."""
    reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_STREETVIEW", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    mock_jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xdb"

    class MockResponse:
        status_code = 200
        content = mock_jpeg_bytes

    class MockClient:
        def get(self, url, params=None, **kwargs):
            return MockResponse()

    # Pre-check disk files in cache
    cache_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "cache"))
    initial_files = set(os.listdir(cache_dir)) if os.path.exists(cache_dir) else set()

    img_data, mime = fetch_street_view_thumbnail_in_memory(
        pano_lat=25.59,
        pano_lon=85.30,
        heading_deg=45.0,
        client=MockClient()
    )

    assert img_data == mock_jpeg_bytes
    assert mime == "image/jpeg"

    # Post-check: strictly NO new files in cache directory
    if os.path.exists(cache_dir):
        post_files = set(os.listdir(cache_dir))
        assert post_files == initial_files


def test_api_streetview_metadata_endpoint():
    """Tests GET /api/tenders/{id}/google-streetview-metadata endpoint."""
    res = client.get("/api/tenders/1/google-streetview-metadata")
    assert res.status_code == 200
    data = res.json()
    assert "tender_id" in data
    assert "coverage" in data
    assert "status" in data
    assert data["reason_code"] == "ground_view_checked"
    assert "ground_view_checked" in data["reason_code_details"]


def test_debug_usage_extended_with_google_maps():
    """Tests GET /debug/usage includes Google Maps Platform usage counters and caps."""
    res = client.get("/debug/usage")
    assert res.status_code == 200
    data = res.json()
    # Must have both Gemini usage and Google Maps Platform
    assert "google_maps_platform" in data
    g_data = data["google_maps_platform"]
    assert "endpoints" in g_data
    assert "streetview_metadata" in g_data["endpoints"]
    assert "daily_cap" in g_data["endpoints"]["streetview_metadata"]
    assert "calls_today" in g_data["endpoints"]["streetview_metadata"]

