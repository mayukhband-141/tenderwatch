import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import math
import numpy as np
import pytest
from packages.geo.ground_resolution import (
    calculate_ground_resolution,
    format_measurement_with_error,
    cross_check_scale_with_lanes,
    compare_measured_against_claim
)
from packages.cv.change_detection import detect_image_changes

def test_ground_resolution_tile_math():
    # Equator at zoom 16: 156543.03392 * cos(0) / 2^16 = ~2.38865 m/px
    res_eq = calculate_ground_resolution(lat=0.0, zoom=16, sensor="esri")
    expected_nominal = 156543.03392 / (2 ** 16)
    assert abs(res_eq["nominal_m_per_px"] - expected_nominal) < 0.01

    # New Delhi (lat ~28.61) at zoom 16
    res_delhi = calculate_ground_resolution(lat=28.6139, zoom=16, sensor="esri")
    expected_delhi = (156543.03392 * math.cos(math.radians(28.6139))) / (2 ** 16)
    assert abs(res_delhi["nominal_m_per_px"] - expected_delhi) < 0.01
    assert res_delhi["error_m_per_px"] > 0.0


def test_real_effective_resolution_sensor_capping():
    # Sentinel-2 native optical resolution is 10.0 m/px
    # Even if requested at zoom 16 (where nominal is ~2.0 m/px), effective resolution cannot exceed 10.0 m/px
    res_s2 = calculate_ground_resolution(lat=25.0, zoom=16, sensor="sentinel-2")
    assert res_s2["effective_m_per_px"] == 10.0
    assert res_s2["is_resampled_coarser"] is True

    # High-resolution Esri at zoom 16 is ~2.16 m/px
    res_esri = calculate_ground_resolution(lat=25.0, zoom=16, sensor="esri")
    assert res_esri["effective_m_per_px"] < 3.0
    assert res_esri["is_resampled_coarser"] is False


def test_measurement_error_bar_formatting():
    # Must format with explicit +/- error margin, never a bare number
    fmt_len = format_measurement_with_error(420.0, 8.4, unit="m", decimals=0)
    assert "+/-" in fmt_len
    assert "420 +/- 8 m" in fmt_len

    fmt_area = format_measurement_with_error(14500.0, 850.0, unit="m²", decimals=0)
    assert "+/-" in fmt_area
    assert "m²" in fmt_area


def test_cross_check_scale_with_lanes():
    # 4-lane highway: standard corridor width ~14-22m
    check_ok = cross_check_scale_with_lanes(measured_width_m=18.5, claimed_lanes=4)
    assert check_ok["evaluated"] is True
    assert check_ok["is_plausible"] is True

    # Wildly inconsistent width (e.g. 150m width for a 2-lane road) flags deviation
    check_deviant = cross_check_scale_with_lanes(measured_width_m=150.0, claimed_lanes=2)
    assert check_deviant["evaluated"] is True
    assert check_deviant["is_plausible"] is False
    assert "deviates" in check_deviant["message"]


def test_compare_measured_against_claim():
    # Claimed 850m, measured 840 +/- 15m (within 20% tolerance)
    comp = compare_measured_against_claim(
        measured_val=840.0,
        measured_err=15.0,
        claimed_val=850.0,
        tolerance_pct=0.20,
        unit="m"
    )
    assert comp["within_tolerance"] is True
    assert comp["delta"] == "-10.0 m"
    assert "+/- 20%" in comp["tolerance_used"]


def test_opencv_contour_metrics_and_solidity():
    # Create synthetic linear bridge: 200px length by 20px width on black background
    h, w = 300, 300
    img_t0 = np.zeros((h, w, 3), dtype=np.uint8)
    img_t1 = np.zeros((h, w, 3), dtype=np.uint8)
    # Draw linear white bar in center: y from 140 to 160, x from 50 to 250
    img_t1[140:160, 50:250] = 255

    claims_spec = {
        "type": "bridge",
        "subtype": "bridge",
        "length_m": 450.0,
        "lanes": 4
    }

    results = detect_image_changes(
        img_t0, img_t1,
        threshold=30,
        lat=25.0,
        zoom=16,
        sensor="esri",
        claims_spec=claims_spec
    )

    assert results["candidate_regions_count"] >= 1
    top_region = results["candidate_regions"][0]

    # Verify existing bbox_pixels preserved unchanged
    assert "bbox_pixels" in top_region
    assert len(top_region["bbox_pixels"]) == 4

    # Verify new OpenCV contour & oriented rectangle metrics
    assert "contour_area_px" in top_region
    assert top_region["contour_area_px"] >= 3500.0 # ~3781px after morphological boundary opening
    assert "solidity" in top_region
    assert top_region["solidity"] >= 0.90 # Solid rectangle has solidity ~ 1.0
    assert "oriented_aspect_ratio" in top_region
    assert top_region["oriented_aspect_ratio"] >= 8.0 # 200 / 20 = 10.0

    # Verify physical ground scaling metrics with error bars
    phys = top_region["metrics_physical"]
    assert "+/-" in phys["length"]
    assert "+/-" in phys["width"]
    assert "+/-" in phys["area_sqm"]
    assert "m" in phys["length"]
    assert phys["length_m"] > 0.0

    # Verify claims spec comparison attached
    comp = top_region["claims_comparison"]
    assert comp is not None
    assert comp["claimed"] == "450.0 m"
    assert "tolerance_used" in comp
