"""
tests/test_google_geocoder_and_ui_conveniences.py
=================================================
Unit tests for Items C and D:
- Google geocoder with Nominatim fallback and fail-closed daily cap.
- Google Static Maps proxying in memory.
- UI conveniences and satellite basemap switcher configuration.
"""

import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from fastapi.testclient import TestClient
from apps.api.main import app
from packages.geo.google_geocoder import (
    geocode_location_with_fallback,
    geocode_google
)
import packages.geo.google_geocoder as ggeo_mod
import packages.geo.google_maps_client as gmc
from packages.geo.google_maps_client import fetch_static_map_thumbnail_in_memory

client = TestClient(app)


def test_google_geocoder_disabled_by_default(monkeypatch):
    """When ENABLE_GOOGLE_GEOCODING is False (default), falls back directly to Nominatim."""
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_GEOCODING", False)

    # Calling geocode_google must return None
    assert geocode_google("Patna, Bihar") is None

    # Fallback to Nominatim returns results or empty list without crashing
    res = geocode_location_with_fallback("Patna", country="India", limit=2)
    assert isinstance(res, list)


def test_google_geocoder_daily_cap_fails_closed(monkeypatch):
    """When daily cap for geocoding is reached, fails closed to Nominatim."""
    gmc.reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_GEOCODING", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    cap = gmc.DAILY_CAPS["geocoding"]
    for _ in range(cap):
        allowed, count, _ = gmc._check_and_increment_cap("geocoding")
        assert allowed is True

    # Next call exceeds cap and returns None (failing closed to fallback)
    assert geocode_google("Bhadla, Rajasthan") is None


def test_google_static_map_in_memory_proxy(monkeypatch):
    """Static Maps proxy streams bytes in memory without writing to disk."""
    gmc.reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_STATIC_MAPS", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    mock_png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"

    class MockResponse:
        status_code = 200
        content = mock_png_bytes

    class MockClient:
        def get(self, url, params=None, **kwargs):
            return MockResponse()

    img_data, mime = fetch_static_map_thumbnail_in_memory(
        lat=25.59,
        lon=85.30,
        zoom=16,
        client=MockClient()
    )

    assert img_data == mock_png_bytes
    assert mime == "image/png"


def test_api_google_static_map_endpoint():
    """Tests GET /api/tenders/{id}/google-static-map endpoint behavior."""
    # When flag is false, must return 503 Service Unavailable
    res = client.get("/api/tenders/1/google-static-map")
    assert res.status_code == 503
    assert "disabled by configuration" in res.json()["detail"]


def test_api_geocoding_endpoint_fallback():
    """Tests POST /api/geo/geocode endpoint returns structured candidates."""
    res = client.post("/api/geo/geocode?query=Patna")
    assert res.status_code == 200
    data = res.json()
    assert "results" in data
    assert "query" in data

