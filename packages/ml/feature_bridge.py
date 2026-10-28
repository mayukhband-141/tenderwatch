"""
packages/ml/feature_bridge.py

Feature Vector Extraction Bridge
================================
Triages physical, morphometric, topological, and temporal signals extracted
during the OpenCV, NOAA ephemeris, and OSM pipeline into a standardized 12-D
feature vector for LightGBM tabular ML evaluation.

Standard 12-D Features:
  x1:  length_m                    - Physical length estimate in meters
  x2:  width_m                     - Physical width estimate in meters
  x3:  aspect_ratio                - Elongation ratio (L / W)
  x4:  solidity                    - Contour area / Convex hull area
  x5:  shadow_height_m             - Inverted vertical height from solar shadow
  x6:  shadow_azimuth_alignment    - Alignment score between shadow and sun azimuth [0.0, 1.0]
  x7:  topological_score           - OSM obstacle crossing alignment score [0.0, 1.0]
  x8:  corridor_distance_m         - Distance to nearest corridor feature in meters
  x9:  temporal_change_fraction    - Optical intensity / area difference fraction [0.0, 1.0]
  x10: temporal_persistence_score  - Multi-temporal persistence consistency [0.0, 1.0]
  x11: street_level_corroborated   - Ground photography check (1.0 = match, 0.0 = none, -1.0 = clash)
  x12: ground_resolution_m_per_px  - Ground Sampling Distance (GSD) in meters/pixel
"""

import math
from typing import Dict, Any, List, Optional

FEATURE_NAMES = [
    "length_m",
    "width_m",
    "aspect_ratio",
    "solidity",
    "shadow_height_m",
    "shadow_azimuth_alignment",
    "topological_score",
    "corridor_distance_m",
    "temporal_change_fraction",
    "temporal_persistence_score",
    "street_level_corroborated",
    "ground_resolution_m_per_px",
]

DEFAULT_FEATURE_VALUES: Dict[str, float] = {
    "length_m": 0.0,
    "width_m": 0.0,
    "aspect_ratio": 1.0,
    "solidity": 0.8,
    "shadow_height_m": 0.0,
    "shadow_azimuth_alignment": 1.0,
    "topological_score": 0.5,
    "corridor_distance_m": 50.0,
    "temporal_change_fraction": 0.0,
    "temporal_persistence_score": 0.5,
    "street_level_corroborated": 0.0,
    "ground_resolution_m_per_px": 0.6,
}


def sanitize_float(val: Any, default: float = 0.0) -> float:
    """Safely converts any input into a finite float without NaN or Inf."""
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (ValueError, TypeError):
        return default


def extract_12d_feature_vector(
    polygon_metrics: Optional[Dict[str, Any]] = None,
    topology_evidence: Optional[Dict[str, Any]] = None,
    temporal_results: Optional[Dict[str, Any]] = None,
    shadow_data: Optional[Dict[str, Any]] = None,
    street_data: Optional[Dict[str, Any]] = None,
    claims_spec: Optional[Any] = None,
    effective_m_per_px: Optional[float] = None,
) -> Dict[str, float]:
    """
    Extracts and standardizes the 12-dimensional physical feature vector
    from all available computer vision, geospatial, and audit data streams.
    """
    poly = polygon_metrics or {}
    topo = topology_evidence or {}
    temp = temporal_results or {}
    shad = shadow_data or {}
    street = street_data or {}

    # x1: length_m
    length_m = poly.get("physical_length_m")
    if length_m is None and claims_spec and hasattr(claims_spec, "length_m"):
        length_m = claims_spec.length_m
    length_m = sanitize_float(length_m, DEFAULT_FEATURE_VALUES["length_m"])

    # x2: width_m
    width_m = poly.get("physical_width_m")
    width_m = sanitize_float(width_m, DEFAULT_FEATURE_VALUES["width_m"])

    # x3: aspect_ratio
    aspect_ratio = poly.get("aspect_ratio")
    aspect_ratio = sanitize_float(aspect_ratio, DEFAULT_FEATURE_VALUES["aspect_ratio"])

    # x4: solidity
    solidity = poly.get("solidity")
    solidity = sanitize_float(solidity, DEFAULT_FEATURE_VALUES["solidity"])

    # x5: shadow_height_m
    shadow_height_m = shad.get("height_m")
    shadow_height_m = sanitize_float(shadow_height_m, DEFAULT_FEATURE_VALUES["shadow_height_m"])

    # x6: shadow_azimuth_alignment
    az_align = shad.get("azimuth_alignment_score", 1.0)
    az_align = sanitize_float(az_align, DEFAULT_FEATURE_VALUES["shadow_azimuth_alignment"])

    # x7: topological_score
    topo_score = topo.get("topological_score")
    topo_score = sanitize_float(topo_score, DEFAULT_FEATURE_VALUES["topological_score"])

    # x8: corridor_distance_m
    corr_dist = topo.get("corridor_distance_m") or topo.get("distance_to_nearest_waterway_m")
    corr_dist = sanitize_float(corr_dist, DEFAULT_FEATURE_VALUES["corridor_distance_m"])

    # x9: temporal_change_fraction
    temp_change = temp.get("change_fraction")
    temp_change = sanitize_float(temp_change, DEFAULT_FEATURE_VALUES["temporal_change_fraction"])

    # x10: temporal_persistence_score
    temp_persist = temp.get("persistence_score") or (0.85 if temp.get("has_change") else 0.5)
    temp_persist = sanitize_float(temp_persist, DEFAULT_FEATURE_VALUES["temporal_persistence_score"])

    # x11: street_level_corroborated
    gt_status = street.get("ground_truth_status", "")
    if gt_status == "GROUND_LEVEL_CORROBORATED":
        street_val = 1.0
    elif gt_status == "GROUND_LEVEL_MISMATCH":
        street_val = -1.0
    else:
        street_val = 0.0

    # x12: ground_resolution_m_per_px
    gsd = effective_m_per_px or poly.get("effective_m_per_px") or poly.get("nominal_gsd_m_per_px")
    gsd = sanitize_float(gsd, DEFAULT_FEATURE_VALUES["ground_resolution_m_per_px"])

    vector = {
        "length_m": round(length_m, 2),
        "width_m": round(width_m, 2),
        "aspect_ratio": round(aspect_ratio, 3),
        "solidity": round(solidity, 3),
        "shadow_height_m": round(shadow_height_m, 2),
        "shadow_azimuth_alignment": round(az_align, 3),
        "topological_score": round(topo_score, 3),
        "corridor_distance_m": round(corr_dist, 2),
        "temporal_change_fraction": round(temp_change, 4),
        "temporal_persistence_score": round(temp_persist, 3),
        "street_level_corroborated": round(street_val, 1),
        "ground_resolution_m_per_px": round(gsd, 3),
    }

    return vector


def vector_to_ordered_list(vector: Dict[str, float]) -> List[float]:
    """Converts a feature vector dictionary to an ordered numerical list for ML inference."""
    return [vector.get(name, DEFAULT_FEATURE_VALUES[name]) for name in FEATURE_NAMES]
