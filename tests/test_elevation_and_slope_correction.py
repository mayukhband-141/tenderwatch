"""
tests/test_elevation_and_slope_correction.py
============================================
Unit tests for Item B: Elevation Sampler & Shadow-Height Slope Correction.

Validates:
1. Flat ground baseline behavior unchanged when slope correction is disabled (default).
2. Uphill and downhill slope height corrections with known analytical ground-truth values.
3. Terrain slope error term propagation in the total error bar.
4. Provider interface with free fallback (Copernicus DEM / Open-Elevation / local).
5. Google Elevation provider flag-off and daily cap fail-closed behaviors.
"""

import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import math
from packages.cv.shadow_height import calculate_height_from_shadow
from packages.geo.elevation_provider import (
    FreeElevationProvider,
    GoogleElevationProvider,
    CompositeElevationProvider,
    offset_lat_lon
)
import packages.geo.google_maps_client as gmc


def test_shadow_height_flat_unchanged_when_flag_off():
    """Default parameters (enable_slope_correction=False) must produce exact baseline values."""
    # L = 30.0m, alpha = 45 deg -> tan(45) = 1.0 -> h = 30.0m
    flat = calculate_height_from_shadow(
        shadow_length_m=30.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0
    )
    assert flat["is_valid"] is True
    assert abs(flat["height_m"] - 30.0) < 0.01
    assert flat["terrain_slope_applied"] is False

    # Providing slope gradient while flag is False must NOT alter results
    with_slope_but_disabled = calculate_height_from_shadow(
        shadow_length_m=30.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
        terrain_slope_gradient=0.15,
        enable_slope_correction=False
    )
    assert with_slope_but_disabled["height_m"] == flat["height_m"]
    assert with_slope_but_disabled["height_err_m"] == flat["height_err_m"]
    assert with_slope_but_disabled["terrain_slope_applied"] is False


def test_shadow_height_uphill_slope_correction():
    """Uphill slope along shadow direction (s > 0) increases required height."""
    # L = 20.0m, alpha = 45 deg, uphill slope gradient s = +0.10 (10% slope)
    # Expected: h = 20.0 * (1.0 + 0.10) = 22.0m, delta = +2.0m
    res = calculate_height_from_shadow(
        shadow_length_m=20.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
        terrain_slope_gradient=0.10,
        terrain_slope_err=0.0,
        enable_slope_correction=True
    )
    assert res["is_valid"] is True
    assert res["terrain_slope_applied"] is True
    assert abs(res["height_m"] - 22.0) < 0.05
    assert abs(res["slope_height_delta_m"] - 2.0) < 0.05


def test_shadow_height_downhill_slope_correction():
    """Downhill slope along shadow direction (s < 0) decreases required height."""
    # L = 20.0m, alpha = 45 deg, downhill slope gradient s = -0.10 (-10% slope)
    # Expected: h = 20.0 * (1.0 - 0.10) = 18.0m, delta = -2.0m
    res = calculate_height_from_shadow(
        shadow_length_m=20.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
        terrain_slope_gradient=-0.10,
        terrain_slope_err=0.0,
        enable_slope_correction=True
    )
    assert res["is_valid"] is True
    assert res["terrain_slope_applied"] is True
    assert abs(res["height_m"] - 18.0) < 0.05
    assert abs(res["slope_height_delta_m"] - (-2.0)) < 0.05


def test_shadow_height_slope_error_propagation():
    """Slope uncertainty term increases the total error bar."""
    base_err = calculate_height_from_shadow(
        shadow_length_m=20.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
        enable_slope_correction=False
    )["height_err_m"]

    # Add slope error of 0.05 (term_slope = (20 * 0.05)^2 = 1.0)
    with_slope_err = calculate_height_from_shadow(
        shadow_length_m=20.0,
        solar_elevation_deg=45.0,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
        terrain_slope_gradient=0.05,
        terrain_slope_err=0.05,
        enable_slope_correction=True
    )["height_err_m"]

    assert with_slope_err > base_err
    expected_err = math.sqrt(base_err**2 + (20.0 * 0.05)**2)
    assert abs(with_slope_err - expected_err) < 0.05


def test_offset_lat_lon_geodesy():
    """Validates destination coordinate calculation along distance and azimuth."""
    # 100 meters due North (bearing 0)
    n_lat, n_lon = offset_lat_lon(25.0, 85.0, distance_m=100.0, azimuth_deg=0.0)
    assert n_lat > 25.0
    assert abs(n_lon - 85.0) < 0.0001


def test_free_elevation_provider():
    """Free elevation provider works offline and computes terrain slope."""
    free_prov = FreeElevationProvider(fallback_elevation_m=150.0)
    elev = free_prov.get_elevation(25.59, 85.30)
    assert elev is not None
    assert elev > 0

    slope_res = free_prov.sample_terrain_slope(25.59, 85.30, azimuth_deg=45.0, distance_m=40.0)
    assert slope_res["available"] is True
    assert slope_res["provider"] == "free_dem_fallback"
    assert "slope_gradient" in slope_res
    assert "slope_angle_deg" in slope_res


def test_google_elevation_disabled_by_default():
    """Google Elevation returns None when disabled and fails closed to Free provider."""
    gmc.reset_google_maps_usage_for_tests()
    orig = gmc.ENABLE_GOOGLE_ELEVATION
    try:
        gmc.ENABLE_GOOGLE_ELEVATION = False
        g_prov = GoogleElevationProvider()
        assert g_prov.get_elevation(25.59, 85.30) is None

        # Composite provider falls back cleanly to free provider
        comp = CompositeElevationProvider()
        elev = comp.get_elevation(25.59, 85.30)
        assert elev is not None
    finally:
        gmc.ENABLE_GOOGLE_ELEVATION = orig


def test_google_elevation_daily_cap_fails_closed(monkeypatch):
    """Google Elevation enforces daily cap ceiling and fails closed."""
    gmc.reset_google_maps_usage_for_tests()
    monkeypatch.setattr(gmc, "ENABLE_GOOGLE_ELEVATION", True)
    monkeypatch.setattr(gmc, "_get_api_key", lambda: "mock_api_key")

    cap = gmc.DAILY_CAPS["elevation"]
    for _ in range(cap):
        allowed, count, m = gmc._check_and_increment_cap("elevation")
        assert allowed is True

    # Next call exceeds cap and fails closed
    g_prov = GoogleElevationProvider()
    assert g_prov.get_elevation(25.59, 85.30) is None

