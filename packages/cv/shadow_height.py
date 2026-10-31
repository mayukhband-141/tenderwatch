"""
Shadow Length & Solar Elevation Height Estimation Module.
Provides defensible physical height estimation from satellite-cast shadows using
astronomical solar position equations with first-principles error propagation.

Formulas:
  h = L * tan(alpha)
  dh = sqrt( (tan(alpha) * dL)^2 + (L * sec^2(alpha) * d_alpha_rad)^2 )
"""

import math
import datetime
from typing import Dict, Any, Optional, Tuple
import numpy as np

# Standard typical height ranges (meters) for civil infrastructure types
TYPICAL_HEIGHT_RANGES = {
    "bridge": (3.0, 45.0),
    "flyover": (4.5, 25.0),
    "railway": (2.0, 30.0),
    "highway": (0.0, 10.0),
    "building": (8.0, 90.0),
    "dam": (15.0, 150.0),
    "barrage": (8.0, 40.0),
    "solar_farm": (0.5, 4.0),
}


def calculate_solar_position(
    lat: float,
    lon: float,
    dt: Optional[datetime.datetime] = None,
) -> Dict[str, float]:
    """
    Computes solar elevation and azimuth using NOAA Solar Position astronomical algorithms.
    If dt is None, defaults to current UTC time.
    If dt has no tzinfo, UTC is assumed.
    """
    if dt is None:
        dt = datetime.datetime.now(datetime.timezone.utc)
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)

    # Convert to Julian Day
    timestamp = dt.timestamp()
    jd = 2440587.5 + (timestamp / 86400.0)
    T = (jd - 2451545.0) / 36525.0

    # Geometric mean longitude of the Sun (degrees)
    L0 = (280.46646 + T * (36000.76983 + T * 0.0003032)) % 360.0

    # Sun mean anomaly (degrees)
    M = (357.52911 + T * (35999.05029 - 0.0001537 * T)) % 360.0

    # Eccentricity of Earth's orbit
    e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T)

    # Sun equation of center
    M_rad = math.radians(M)
    C = (
        math.sin(M_rad) * (1.914602 - T * (0.004817 + 0.000014 * T))
        + math.sin(2 * M_rad) * (0.019993 - 0.000101 * T)
        + math.sin(3 * M_rad) * 0.000289
    )

    # Sun true longitude & apparent longitude
    true_long = L0 + C
    omega = 125.04 - 1934.136 * T
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))

    # Mean obliquity of ecliptic
    obliq = 23.439291 - T * (0.0130042 + 0.00000016 * T)
    obliq_corr = obliq + 0.00256 * math.cos(math.radians(omega))

    # Sun declination
    sin_dec = math.sin(math.radians(obliq_corr)) * math.sin(math.radians(app_long))
    dec_rad = math.asin(max(-1.0, min(1.0, sin_dec)))
    dec_deg = math.degrees(dec_rad)

    # Equation of time (minutes)
    var_y = math.tan(math.radians(obliq_corr) / 2.0) ** 2
    L0_rad = math.radians(L0)
    eq_time = 4.0 * math.degrees(
        var_y * math.sin(2 * L0_rad)
        - 2 * e * math.sin(M_rad)
        + 4 * e * var_y * math.sin(M_rad) * math.cos(2 * L0_rad)
        - 0.5 * (var_y**2) * math.sin(4 * L0_rad)
        - 1.25 * (e**2) * math.sin(2 * M_rad)
    )

    # Solar time calculation
    time_offset = eq_time + 4.0 * lon
    t_min = dt.hour * 60.0 + dt.minute + dt.second / 60.0 + dt.microsecond / 60000000.0
    true_solar_time = (t_min + time_offset) % 1440.0

    hour_angle_deg = (true_solar_time / 4.0) - 180.0
    if hour_angle_deg < -180.0:
        hour_angle_deg += 360.0

    phi = math.radians(lat)
    ha_rad = math.radians(hour_angle_deg)

    # Solar zenith angle
    cos_zenith = math.sin(phi) * math.sin(dec_rad) + math.cos(phi) * math.cos(dec_rad) * math.cos(ha_rad)
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    zenith_deg = math.degrees(math.acos(cos_zenith))
    elevation_deg = 90.0 - zenith_deg

    # Solar azimuth angle (measured clockwise from North = 0 deg)
    zenith_rad = math.radians(zenith_deg)
    if math.sin(zenith_rad) != 0:
        sin_az = -math.sin(ha_rad) * math.cos(dec_rad) / math.sin(zenith_rad)
        cos_az = (math.sin(dec_rad) - math.sin(phi) * math.cos(zenith_rad)) / (
            math.cos(phi) * math.sin(zenith_rad)
        )
        azimuth_deg = math.degrees(math.atan2(sin_az, cos_az)) % 360.0
    else:
        azimuth_deg = 180.0

    # Shadow cast azimuth is 180 degrees opposite to the sun's position
    shadow_azimuth_deg = (azimuth_deg + 180.0) % 360.0

    return {
        "solar_elevation_deg": round(elevation_deg, 2),
        "solar_azimuth_deg": round(azimuth_deg, 2),
        "solar_zenith_deg": round(zenith_deg, 2),
        "shadow_direction_deg": round(shadow_azimuth_deg, 2),
        "equation_of_time_min": round(eq_time, 2),
        "declination_deg": round(dec_deg, 2),
    }


def calculate_height_from_shadow(
    shadow_length_m: float,
    solar_elevation_deg: float,
    shadow_length_err_m: float = 1.0,
    solar_elevation_err_deg: float = 1.0,
    terrain_slope_gradient: Optional[float] = None,
    terrain_slope_err: float = 0.0,
    enable_slope_correction: bool = False,
) -> Dict[str, Any]:
    """
    Computes structure height h from shadow length L and solar elevation alpha:
      Flat terrain: h = L * tan(alpha)
      Sloped terrain (slope gradient s = tan(theta) along shadow direction):
        h = L * (tan(alpha) + s)

    Error propagation:
      dh = sqrt( (tan(alpha) * dL)^2 + (L * sec^2(alpha) * d_alpha_rad)^2 + (L * d_s)^2 )
    """
    if shadow_length_m <= 0:
        return {
            "height_m": 0.0,
            "height_err_m": 0.0,
            "height_formatted": "0.0 +/- 0.0 m",
            "is_valid": False,
            "reason": "Shadow length must be positive",
        }

    # Sun must be above horizon and not excessively grazing (<5 deg) or directly overhead (>88 deg)
    if solar_elevation_deg <= 5.0 or solar_elevation_deg >= 88.0:
        return {
            "height_m": 0.0,
            "height_err_m": 0.0,
            "height_formatted": "N/A",
            "is_valid": False,
            "reason": f"Solar elevation {solar_elevation_deg:.1f}° is unsuitable for shadow height inversion (must be 5°-88°)",
        }

    alpha_rad = math.radians(solar_elevation_deg)
    tan_alpha = math.tan(alpha_rad)
    cos_alpha = math.cos(alpha_rad)
    sec2_alpha = 1.0 / (cos_alpha**2)

    # Apply slope correction only when enabled and slope is provided
    s = float(terrain_slope_gradient) if (enable_slope_correction and terrain_slope_gradient is not None) else 0.0
    effective_tan = tan_alpha + s
    height_m = max(0.0, shadow_length_m * effective_tan)

    d_alpha_rad = math.radians(solar_elevation_err_deg)
    term_L = (tan_alpha * shadow_length_err_m) ** 2
    term_alpha = (shadow_length_m * sec2_alpha * d_alpha_rad) ** 2
    term_slope = ((shadow_length_m * terrain_slope_err) ** 2) if (enable_slope_correction and terrain_slope_err > 0.0) else 0.0

    height_err_m = math.sqrt(term_L + term_alpha + term_slope)

    # Format cleanly with explicit error bounds
    h_rounded = round(height_m, 1)
    err_rounded = max(0.5, round(height_err_m, 1))

    res = {
        "height_m": round(height_m, 2),
        "height_err_m": round(height_err_m, 2),
        "height_formatted": f"{h_rounded} +/- {err_rounded} m",
        "shadow_length_m": round(shadow_length_m, 2),
        "shadow_length_err_m": round(shadow_length_err_m, 2),
        "solar_elevation_deg": round(solar_elevation_deg, 2),
        "is_valid": True,
        "reason": "Defensible shadow-to-height inversion with error propagation",
    }

    if enable_slope_correction and terrain_slope_gradient is not None:
        flat_height_m = shadow_length_m * tan_alpha
        res["terrain_slope_applied"] = True
        res["terrain_slope_gradient"] = round(s, 4)
        res["slope_height_delta_m"] = round(height_m - flat_height_m, 2)
    else:
        res["terrain_slope_applied"] = False

    return res


def estimate_shadow_from_patch(
    image_np: np.ndarray,
    bbox_xyxy: Tuple[int, int, int, int],
    solar_azimuth_deg: float,
    effective_m_per_px: float,
    max_search_px: int = 50,
) -> Dict[str, Any]:
    """
    Detects adjacent shadow extent along the shadow azimuth direction (opposite to sun).
    Searches outside bbox boundary for low-luminance pixels.
    """
    if image_np is None or image_np.size == 0:
        return {"detected": False, "shadow_px": 0.0, "reason": "No image patch"}

    # Convert to grayscale / luminance
    if len(image_np.shape) == 3 and image_np.shape[2] >= 3:
        # Standard luminance formula
        gray = 0.299 * image_np[:, :, 0] + 0.587 * image_np[:, :, 1] + 0.114 * image_np[:, :, 2]
    else:
        gray = image_np.squeeze().astype(float)

    h_img, w_img = gray.shape[:2]
    x1, y1, x2, y2 = bbox_xyxy
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0

    # Direction opposite to sun:
    shadow_dir_deg = (solar_azimuth_deg + 180.0) % 360.0
    shadow_rad = math.radians(shadow_dir_deg)

    # Unit step in image coords (North is up = -y, East is right = +x)
    dx = math.sin(shadow_rad)
    dy = -math.cos(shadow_rad)

    # Baseline threshold: background median luminance
    bg_lum = float(np.median(gray))
    shadow_thresh = max(20.0, bg_lum * 0.55)

    # Trace along shadow direction from the structure edge
    edge_x = cx + ((x2 - x1) / 2.0) * dx
    edge_y = cy + ((y2 - y1) / 2.0) * dy

    shadow_px = 0
    consecutive_shadow = 0

    for step in range(1, max_search_px):
        px = int(round(edge_x + step * dx))
        py = int(round(edge_y + step * dy))
        if 0 <= px < w_img and 0 <= py < h_img:
            lum = gray[py, px]
            if lum < shadow_thresh:
                consecutive_shadow += 1
                shadow_px = step
            else:
                if consecutive_shadow >= 2:
                    break
        else:
            break

    if shadow_px >= 2:
        shadow_m = shadow_px * effective_m_per_px
        err_m = 1.0 * effective_m_per_px
        return {
            "detected": True,
            "shadow_px": shadow_px,
            "shadow_length_m": round(shadow_m, 2),
            "shadow_length_err_m": round(err_m, 2),
            "shadow_direction_deg": round(shadow_dir_deg, 1),
            "confidence": 0.75,
        }
    else:
        return {
            "detected": False,
            "shadow_px": 0,
            "shadow_length_m": 0.0,
            "shadow_length_err_m": 0.0,
            "reason": "No prominent continuous shadow detected along solar cast vector",
        }


def evaluate_height_consistency(
    project_type: str,
    estimated_height_m: float,
    height_err_m: float = 0.0,
    claimed_height_m: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Evaluates whether estimated height is consistent with claimed or typical civil engineering bounds.
    Never claims fraud; scores consistency softly in [0.10, 1.00].
    """
    pt = (project_type or "bridge").lower()
    min_typ, max_typ = TYPICAL_HEIGHT_RANGES.get(pt, (2.0, 50.0))

    target_h = claimed_height_m if claimed_height_m is not None else (min_typ + max_typ) / 2.0
    tol = max(height_err_m, (max_typ - min_typ) / 2.0)

    # Within typical engineering range
    if min_typ <= estimated_height_m <= max_typ:
        score = 0.90
        status = "CONSISTENT"
        notes = f"Estimated height within typical {pt} envelope ({min_typ}-{max_typ}m)"
    elif estimated_height_m < min_typ:
        diff = min_typ - estimated_height_m
        score = max(0.30, 0.90 - (diff / max(1.0, min_typ)) * 0.5)
        status = "POTENTIAL_MISMATCH" if diff > 5.0 else "CONSISTENT"
        notes = f"Estimated height ({estimated_height_m:.1f}m) slightly below typical minimum {min_typ}m"
    else:
        diff = estimated_height_m - max_typ
        score = max(0.35, 0.90 - (diff / max(1.0, max_typ)) * 0.5)
        status = "POTENTIAL_MISMATCH" if diff > 15.0 else "CONSISTENT"
        notes = f"Estimated height ({estimated_height_m:.1f}m) exceeds typical maximum {max_typ}m"

    return {
        "score": round(score, 2),
        "status": status,
        "typical_range": [min_typ, max_typ],
        "claimed_height_m": claimed_height_m,
        "notes": notes,
    }
