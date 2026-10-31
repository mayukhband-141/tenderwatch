"""
Ground-Resolution Scaling & Error Bar Propagation.
Computes ground sample distance (GSD / m per pixel) from Web Mercator tile math:
  m/px = 156543.03392 * cos(lat) / 2^z
Accounts for effective sensor resolution vs requested zoom level.
Formats all physical measurements with explicit error bars (e.g. '420 +/- 8 m').
"""
import math
from typing import Dict, Any, Optional, Tuple

WEB_MERCATOR_EQUATOR_METERS_PER_PIXEL = 156543.03392

# Sensor native Ground Sampling Distances (GSD in meters)
SENSOR_NATIVE_GSD = {
    "sentinel-2": 10.0,
    "sentinel-1": 10.0,
    "landsat-8": 30.0,
    "landsat-9": 30.0,
    "esri": 0.6,
    "maxar": 0.5,
    "default": 1.0
}

def calculate_ground_resolution(
    lat: float,
    zoom: int,
    sensor: str = "esri"
) -> Dict[str, Any]:
    """
    Calculates nominal and effective ground resolution (m/px) for a given latitude and zoom.
    Effective resolution accounts for sensor physical limits (e.g. Sentinel-2 cannot exceed 10m/px).
    """
    lat_rad = math.radians(lat)
    nominal_m_per_px = (WEB_MERCATOR_EQUATOR_METERS_PER_PIXEL * math.cos(lat_rad)) / (2.0 ** zoom)

    sensor_key = sensor.lower().strip()
    native_gsd = SENSOR_NATIVE_GSD.get(sensor_key, SENSOR_NATIVE_GSD["default"])

    # If requested zoom produces smaller pixels than the physical sensor, effective resolution
    # is capped by physical native GSD
    effective_m_per_px = max(nominal_m_per_px, native_gsd)
    
    # Uncertainty margin from projection distortion and pixel interpolation (~4-6%)
    res_error_m_per_px = effective_m_per_px * 0.05

    return {
        "lat": lat,
        "zoom": zoom,
        "sensor": sensor,
        "nominal_m_per_px": round(nominal_m_per_px, 4),
        "effective_m_per_px": round(effective_m_per_px, 4),
        "error_m_per_px": round(res_error_m_per_px, 4),
        "is_resampled_coarser": nominal_m_per_px < native_gsd
    }

def format_measurement_with_error(
    value: float,
    error: float,
    unit: str = "m",
    decimals: int = 1
) -> str:
    """
    Formats a measurement string with explicit error margin, e.g. '420 +/- 8 m'.
    Never outputs a bare number.
    """
    if decimals == 0:
        val_str = str(int(round(value)))
        err_str = str(max(1, int(round(error))))
    else:
        val_str = f"{value:.{decimals}f}"
        err_str = f"{max(0.1, error):.{decimals}f}"
    return f"{val_str} +/- {err_str} {unit}"

def cross_check_scale_with_lanes(
    measured_width_m: float,
    claimed_lanes: Optional[int]
) -> Dict[str, Any]:
    """
    Sanity check comparing measured linear width against standard highway lane geometry.
    IRC (Indian Roads Congress) standards: 3.5m - 3.75m per lane + shoulders (1.5 - 2.5m).
    Sanity check only — never hard-fails.
    """
    if not claimed_lanes or claimed_lanes <= 0:
        return {
            "evaluated": False,
            "status": "no_lane_claim",
            "message": "No lane count specified in tender claims spec"
        }

    # Expected range for N lanes
    min_expected_w = (claimed_lanes * 3.2)
    max_expected_w = (claimed_lanes * 4.2) + 6.0 # includes median and paved shoulders

    is_plausible = (min_expected_w * 0.6) <= measured_width_m <= (max_expected_w * 1.6)

    return {
        "evaluated": True,
        "claimed_lanes": claimed_lanes,
        "measured_width_m": round(measured_width_m, 1),
        "expected_range_m": f"{round(min_expected_w, 1)} - {round(max_expected_w, 1)} m",
        "is_plausible": is_plausible,
        "message": (
            f"Measured width {round(measured_width_m, 1)} m is compatible with {claimed_lanes}-lane corridor"
            if is_plausible
            else f"Measured width {round(measured_width_m, 1)} m deviates from standard {claimed_lanes}-lane envelope ({round(min_expected_w, 1)}-{round(max_expected_w, 1)} m)"
        )
    }

def compare_measured_against_claim(
    measured_val: float,
    measured_err: float,
    claimed_val: Optional[float],
    tolerance_pct: float = 0.20,
    unit: str = "m"
) -> Dict[str, Any]:
    """
    Compares measured dimension (with error bar) to declared tender value.
    Reports delta and tolerance used.
    """
    measured_str = format_measurement_with_error(measured_val, measured_err, unit=unit)
    if claimed_val is None or claimed_val <= 0:
        return {
            "measured": measured_str,
            "claimed": None,
            "delta": None,
            "tolerance_used": f"+/- {int(tolerance_pct * 100)}%",
            "within_tolerance": True,
            "status": "unclaimed_metric"
        }

    delta = round(measured_val - claimed_val, 1)
    allowed_tolerance = max(measured_err * 2.0, claimed_val * tolerance_pct)
    within_tol = abs(delta) <= allowed_tolerance

    return {
        "measured": measured_str,
        "claimed": f"{round(claimed_val, 1)} {unit}",
        "delta": f"{'+' if delta >= 0 else ''}{delta} {unit}",
        "delta_raw": delta,
        "tolerance_used": f"+/- {int(tolerance_pct * 100)}% (or +/- {round(allowed_tolerance, 1)} {unit})",
        "within_tolerance": within_tol,
        "status": "consistent_dimension" if within_tol else "dimension_discrepancy"
    }


def calculate_polygon_metrics(
    contour: Any,
    effective_m_per_px: float = 0.6
) -> Dict[str, Any]:
    """
    Computes physical dimensions and morphometric ratios from an OpenCV contour:
    length, width, aspect ratio, area, solidity.
    """
    import cv2
    import numpy as np

    if contour is None or len(contour) < 3:
        return {
            "is_valid": False,
            "physical_length_m": 0.0,
            "physical_width_m": 0.0,
            "aspect_ratio": 1.0,
            "solidity": 0.0,
            "physical_area_sqm": 0.0
        }

    c_area = float(cv2.contourArea(contour))
    hull = cv2.convexHull(contour)
    hull_area = float(cv2.contourArea(hull))
    solidity = round(c_area / hull_area, 3) if hull_area > 0 else 1.0

    rect = cv2.minAreaRect(contour)
    (cx, cy), (rw, rh), angle = rect
    length_px = float(max(rw, rh))
    width_px = float(min(rw, rh))
    aspect_ratio = round(length_px / max(1.0, width_px), 2)

    length_m = round(length_px * effective_m_per_px, 1)
    width_m = round(width_px * effective_m_per_px, 1)
    area_sqm = round(c_area * (effective_m_per_px ** 2), 1)
    length_err_m = max(1.5, round(effective_m_per_px * 1.5, 1))

    return {
        "is_valid": True,
        "physical_length_m": length_m,
        "physical_length_err_m": length_err_m,
        "physical_width_m": width_m,
        "aspect_ratio": aspect_ratio,
        "solidity": solidity,
        "physical_area_sqm": area_sqm,
        "pixel_area": c_area
    }

