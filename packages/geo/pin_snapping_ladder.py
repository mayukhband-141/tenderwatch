"""
Pin Snapping Ladder for TenderWatch.
Executes a multi-tier snapping ladder:
  (a) Overpass candidates: bridge=yes ways near seed point matched by name,
      plus waterway x highway (or railway x highway) intersections.
  (b) Local patch classifier: clean interface and stub for local models.
  (c) Manual drag fallback.
"""
import math
import logging
from typing import Dict, Any, List, Optional, Tuple
from packages.geo.topological_gate import (
    query_overpass_features,
    haversine_distance,
    score_candidate_pin_topology
)

logger = logging.getLogger("tenderwatch.pin_snapping_ladder")

class LocalBridgePatchClassifierStub:
    """
    Tier (b) interface: Local patch classifier trained on OSM-tagged bridges.
    Clean interface preserved for future local weights deployment.
    """
    def __init__(self, model_path: Optional[str] = None):
        self.model_path = model_path
        self.is_trained = False

    def predict(self, image_patch, lat: float, lon: float) -> Dict[str, Any]:
        """
        Inference stub returning structured predictions.
        Will evaluate local convolutional/vision weights once trained.
        """
        return {
            "bridge_detected": False,
            "confidence": 0.0,
            "status": "stub_not_trained",
            "model_name": "local_bridge_patch_classifier_v0_stub",
            "coords": (lat, lon)
        }

def find_intersections(
    ways_1: List[Dict[str, Any]],
    ways_2: List[Dict[str, Any]],
    max_dist_m: float = 35.0
) -> List[Dict[str, Any]]:
    """
    Finds proximity intersections between two sets of OSM ways (e.g. waterway x highway).
    """
    intersections = []
    for w1 in ways_1:
        pts1 = w1.get("geometry", [])
        w1_name = w1.get("tags", {}).get("name", "")
        for w2 in ways_2:
            pts2 = w2.get("geometry", [])
            w2_name = w2.get("tags", {}).get("name", "")
            for p1 in pts1:
                lat1, lon1 = p1.get("lat"), p1.get("lon")
                if lat1 is None:
                    continue
                for p2 in pts2:
                    lat2, lon2 = p2.get("lat"), p2.get("lon")
                    if lat2 is None:
                        continue
                    d = haversine_distance(lat1, lon1, lat2, lon2)
                    if d <= max_dist_m:
                        intersections.append({
                            "lat": round((lat1 + lat2) / 2.0, 5),
                            "lon": round((lon1 + lon2) / 2.0, 5),
                            "distance_between_nodes_m": round(d, 1),
                            "way1_name": w1_name,
                            "way2_name": w2_name
                        })
                        break
    return intersections

def get_snapping_candidates(
    seed_lat: float,
    seed_lon: float,
    claims_spec: Dict[str, Any],
    radius_m: int = 2000,
    mock_elements: Optional[List[Dict[str, Any]]] = None
) -> List[Dict[str, Any]]:
    """
    Tier (a): Scans Overpass features around the seed point to find:
      1. bridge=yes ways near seed, matched by tender name if present.
      2. Obstacle crossings (waterway x highway or railway x highway).
    Returns ranked list of candidate locations with rationale and distance.
    """
    crosses = claims_spec.get("crosses", {})
    cross_kind = str(crosses.get("kind", "river")).lower()
    claimed_name = (crosses.get("name") or "").lower().strip()
    subtype = str(claims_spec.get("subtype", "bridge")).lower()

    if mock_elements is not None:
        elements = mock_elements
    else:
        elements, _ = query_overpass_features(seed_lat, seed_lon, radius_m=radius_m)

    bridge_ways = []
    water_ways = []
    rail_ways = []
    road_ways = []

    for el in elements:
        tags = el.get("tags", {})
        if tags.get("bridge") == "yes":
            bridge_ways.append(el)
        if tags.get("waterway") or tags.get("natural") == "water":
            water_ways.append(el)
        elif tags.get("railway"):
            rail_ways.append(el)
        elif tags.get("highway"):
            road_ways.append(el)

    candidates: List[Dict[str, Any]] = []

    # 1. bridge=yes candidate ways
    for bw in bridge_ways:
        tags = bw.get("tags", {})
        name = tags.get("name") or tags.get("name:en") or tags.get("ref") or "Unnamed Bridge"
        geom = bw.get("geometry", [])
        if not geom:
            continue
        # Use midpoint of bridge way
        mid_pt = geom[len(geom) // 2]
        c_lat, c_lon = mid_pt.get("lat"), mid_pt.get("lon")
        if c_lat is None or c_lon is None:
            continue
        dist = haversine_distance(seed_lat, seed_lon, c_lat, c_lon)
        
        name_match = bool(claimed_name and claimed_name in name.lower())
        score = 0.95 if name_match else (0.85 if dist <= 500 else 0.75)
        
        candidates.append({
            "tier": "tier_a_overpass_bridge_way",
            "lat": c_lat,
            "lon": c_lon,
            "offset_meters": round(dist, 1),
            "feature_name": name,
            "score": round(score, 2),
            "reason": f"Existing mapped bridge way '{name}' at {int(dist)}m" + (" (matches claimed name)" if name_match else "")
        })

    # 2. Crossing intersection candidates
    target_obstacle_ways = rail_ways if (cross_kind == "rail" or subtype in ("rob", "rub")) else water_ways
    intersections = find_intersections(road_ways, target_obstacle_ways, max_dist_m=40.0)

    for inter in intersections[:5]: # Top 5 nearest intersections
        i_lat, i_lon = inter["lat"], inter["lon"]
        dist = haversine_distance(seed_lat, seed_lon, i_lat, i_lon)
        label = f"{inter.get('way1_name') or 'Road'} x {inter.get('way2_name') or cross_kind.capitalize()}"
        candidates.append({
            "tier": "tier_a_corridor_intersection",
            "lat": i_lat,
            "lon": i_lon,
            "offset_meters": round(dist, 1),
            "feature_name": label,
            "score": 0.80 if dist <= 600 else 0.65,
            "reason": f"Corridor intersection ({label}) at {int(dist)}m"
        })

    # Sort candidates by combined score and proximity
    candidates.sort(key=lambda c: (-c["score"], c["offset_meters"]))
    return candidates

def evaluate_pin_ladder(
    seed_lat: float,
    seed_lon: float,
    claims_spec: Dict[str, Any],
    patch_image=None
) -> Dict[str, Any]:
    """
    Executes the full snapping ladder:
      (a) Overpass candidates
      (b) Local patch classifier stub
      (c) Manual drag fallback
    """
    # Tier (a)
    overpass_candidates = get_snapping_candidates(seed_lat, seed_lon, claims_spec)
    if overpass_candidates:
        best = overpass_candidates[0]
        return {
            "snapped": True,
            "method": best["tier"],
            "lat": best["lat"],
            "lon": best["lon"],
            "offset_meters": best["offset_meters"],
            "reason": best["reason"],
            "candidates": overpass_candidates
        }

    # Tier (b) - Local patch classifier stub
    classifier = LocalBridgePatchClassifierStub()
    stub_pred = classifier.predict(patch_image, seed_lat, seed_lon)
    if stub_pred.get("bridge_detected"):
        return {
            "snapped": True,
            "method": "tier_b_local_patch_classifier",
            "lat": seed_lat,
            "lon": seed_lon,
            "offset_meters": 0.0,
            "reason": "Local patch classifier confirmed bridge features",
            "candidates": []
        }

    # Tier (c) - Manual drag fallback
    return {
        "snapped": False,
        "method": "tier_c_manual_pin",
        "lat": seed_lat,
        "lon": seed_lon,
        "offset_meters": 0.0,
        "reason": "Retained manual coordinate (no high-confidence Overpass snapping candidates)",
        "candidates": []
    }
