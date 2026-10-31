"""
TenderWatch Soft Topological Gate.
Validates and scores candidate geospatial pins against structured Claims Specs
using OpenStreetMap / Overpass topology queries (waterways, railways, highways, existing bridge ways).
Soft-scoring: never hard-fails, produces evidence strings, caches queries, and handles timeouts gracefully.
"""
import os
import math
import json
import hashlib
import logging
from typing import Dict, Any, List, Optional, Tuple
import httpx

logger = logging.getLogger("tenderwatch.topological_gate")

ENABLE_TOPOLOGICAL_GATE = os.getenv("ENABLE_TOPOLOGICAL_GATE", "true").lower() in ("true", "1")
OVERPASS_API_URL = os.getenv("OVERPASS_API_URL", "https://overpass-api.de/api/interpreter")
CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "overpass"))
os.makedirs(CACHE_DIR, exist_ok=True)

def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great-circle distance between two points in meters."""
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c

def _get_cache_path(lat: float, lon: float, radius_m: int) -> str:
    key = f"{round(lat, 3)}_{round(lon, 3)}_{radius_m}"
    md5 = hashlib.md5(key.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, f"overpass_{md5}.json")

def query_overpass_features(
    lat: float,
    lon: float,
    radius_m: int = 1000,
    timeout_sec: float = 6.0
) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Queries Overpass API for ways with waterway, railway, highway, or bridge tags around (lat, lon).
    Returns (elements_list, is_cached). Returns empty list on network timeout or failure.
    """
    cache_file = _get_cache_path(lat, lon, radius_m)
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("elements", []), True
        except Exception as e:
            logger.debug(f"Failed to read Overpass cache: {e}")

    # Overpass QL query retrieving geometries
    query = f"""
    [out:json][timeout:5];
    (
      way["waterway"](around:{radius_m},{lat},{lon});
      way["natural"="water"](around:{radius_m},{lat},{lon});
      way["railway"](around:{radius_m},{lat},{lon});
      way["highway"](around:{radius_m},{lat},{lon});
      way["bridge"="yes"](around:{radius_m},{lat},{lon});
    );
    out tags geom 50;
    """

    headers = {"User-Agent": "TenderWatch-Audit/1.0 (https://tenderwatch.org)"}
    try:
        with httpx.Client(timeout=timeout_sec, headers=headers) as client:
            resp = client.post(OVERPASS_API_URL, data={"data": query})
            if resp.status_code == 200:
                data = resp.json()
                elements = data.get("elements", [])
                try:
                    with open(cache_file, "w", encoding="utf-8") as f:
                        json.dump({"elements": elements}, f)
                except Exception:
                    pass
                return elements, False
            else:
                logger.warning(f"Overpass returned HTTP {resp.status_code}")
                try:
                    with open(cache_file, "w", encoding="utf-8") as f:
                        json.dump({"elements": []}, f)
                except Exception:
                    pass
    except Exception as e:
        logger.info(f"Overpass API call skipped or timed out gracefully: {e}")
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"elements": []}, f)
        except Exception:
            pass

    return [], False

def score_candidate_pin_topology(
    lat: float,
    lon: float,
    claims_spec: Dict[str, Any],
    radius_m: int = 1200,
    mock_elements: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """
    Soft topological gate:
    Evaluates candidate pin against claims spec requirements (waterway, railway, highway, bridge).
    Returns soft score (0.0 to 1.0) and human-readable evidence list. Never hard-fails.
    """
    if not ENABLE_TOPOLOGICAL_GATE:
        return {
            "score": 1.0,
            "matches_claim": True,
            "evidence": ["Topological gate evaluation bypassed (feature flag disabled)"],
            "status": "disabled",
            "nearest_distance_m": None,
            "feature_name": None
        }

    crosses = claims_spec.get("crosses", {})
    cross_kind = str(crosses.get("kind", "none")).lower()
    cross_name = (crosses.get("name") or "").lower().strip()
    subtype = str(claims_spec.get("subtype", "general")).lower()
    proj_type = str(claims_spec.get("type", "other")).lower()

    if mock_elements is not None:
        elements = mock_elements
        is_cached = True
    else:
        elements, is_cached = query_overpass_features(lat, lon, radius_m=radius_m)

    evidence: List[str] = []
    nearest_dist: Optional[float] = None
    nearest_name: Optional[str] = None
    found_target = False
    existing_bridge_way = False

    # Inspect all returned ways
    min_water_dist = float("inf")
    water_name = None
    min_rail_dist = float("inf")
    rail_name = None
    min_road_dist = float("inf")
    road_name = None

    for elem in elements:
        tags = elem.get("tags", {})
        geometry = elem.get("geometry", [])

        # Check for existing bridge=yes
        if tags.get("bridge") == "yes":
            existing_bridge_way = True

        elem_name = tags.get("name") or tags.get("name:en") or tags.get("ref") or ""

        # Measure distance to nearest point on way
        elem_min_d = float("inf")
        for pt in geometry:
            p_lat, p_lon = pt.get("lat"), pt.get("lon")
            if p_lat is not None and p_lon is not None:
                d = haversine_distance(lat, lon, p_lat, p_lon)
                if d < elem_min_d:
                    elem_min_d = d

        if elem_min_d == float("inf"):
            continue

        if tags.get("waterway") or tags.get("natural") == "water":
            if elem_min_d < min_water_dist:
                min_water_dist = elem_min_d
                water_name = elem_name
        elif tags.get("railway"):
            if elem_min_d < min_rail_dist:
                min_rail_dist = elem_min_d
                rail_name = elem_name
        elif tags.get("highway"):
            if elem_min_d < min_road_dist:
                min_road_dist = elem_min_d
                road_name = elem_name

    # Determine match based on claims spec
    if cross_kind in ("river", "canal"):
        if min_water_dist < float("inf"):
            nearest_dist = round(min_water_dist, 1)
            nearest_name = water_name
            found_target = True
            name_str = f" ({water_name})" if water_name else ""
            evidence.append(f"Waterway{name_str} detected {int(min_water_dist)} m away, matches claimed water crossing")
            
            # Check for name match bonus
            if cross_name and water_name and cross_name in water_name.lower():
                evidence.append(f"Named waterway matches tender claim '{cross_name}'")
        else:
            evidence.append(f"No mapped waterway detected within {radius_m} m of pin coordinates")

    elif cross_kind == "rail" or subtype in ("rob", "rub"):
        if min_rail_dist < float("inf"):
            nearest_dist = round(min_rail_dist, 1)
            nearest_name = rail_name
            found_target = True
            name_str = f" ({rail_name})" if rail_name else ""
            evidence.append(f"Railway track{name_str} detected {int(min_rail_dist)} m away, matches claimed ROB/RUB rail crossing")
        else:
            evidence.append(f"No mapped railway line detected within {radius_m} m for claimed railway over/under bridge")

    elif cross_kind == "road" or subtype in ("flyover", "underpass"):
        if min_road_dist < float("inf"):
            nearest_dist = round(min_road_dist, 1)
            nearest_name = road_name
            found_target = True
            name_str = f" ({road_name})" if road_name else ""
            evidence.append(f"Roadway corridor{name_str} detected {int(min_road_dist)} m away, matches claimed road/flyover alignment")
        else:
            evidence.append(f"No mapped road corridor detected within {radius_m} m of pin coordinates")

    else:
        # Standalone structure or non-crossing (solar farm, building, general highway)
        found_target = True
        evidence.append(f"Topological check: No obstacle crossing required for {proj_type} / {subtype}")

    if existing_bridge_way:
        evidence.append("Existing mapped bridge structure (bridge=yes) found in nearby OpenStreetMap network")

    # Soft Scoring calculation
    if cross_kind in ("river", "canal", "rail", "road"):
        if found_target and nearest_dist is not None:
            if nearest_dist <= 150:
                score = 0.95
            elif nearest_dist <= 400:
                score = 0.85
            elif nearest_dist <= 800:
                score = 0.70
            else:
                score = 0.55
        else:
            # Did not find target in Overpass; soft score between 0.40 and 0.50 (never 0, since OSM can have missing minor streams)
            score = 0.45
    else:
        score = 0.90

    if cross_name and nearest_name and cross_name in nearest_name.lower():
        score = min(1.0, score + 0.05)

    if existing_bridge_way and proj_type == "bridge":
        score = min(1.0, score + 0.05)

    return {
        "score": round(score, 2),
        "matches_claim": found_target and (nearest_dist is None or nearest_dist <= 600),
        "evidence": evidence,
        "nearest_distance_m": nearest_dist,
        "feature_name": nearest_name,
        "existing_bridge_detected": existing_bridge_way,
        "is_cached": is_cached,
        "status": "evaluated" if elements else "offline_or_empty"
    }


class TopologicalGate:
    """Class wrapper for topological verification gate."""
    def verify_pin(self, lat: float, lon: float, claims_spec: Any) -> Dict[str, Any]:
        c_dict = claims_spec.to_dict() if hasattr(claims_spec, "to_dict") else (claims_spec or {})
        raw_res = score_candidate_pin_topology(lat, lon, c_dict)
        score = raw_res["score"]
        status = "CONSISTENT" if score >= 0.70 else ("POTENTIAL_MISMATCH" if score < 0.35 else "INCONCLUSIVE")
        summary = "; ".join(raw_res["evidence"]) if raw_res["evidence"] else "Topological alignment evaluated"
        return {
            "topological_score": score,
            "status": status,
            "declared_obstacles": raw_res["evidence"],
            "evidence_summary": summary,
            "nearest_distance_m": raw_res.get("nearest_distance_m"),
            "feature_name": raw_res.get("feature_name"),
            "raw": raw_res,
        }


_gate_singleton = None


def get_topological_gate() -> TopologicalGate:
    """Returns singleton instance of TopologicalGate."""
    global _gate_singleton
    if _gate_singleton is None:
        _gate_singleton = TopologicalGate()
    return _gate_singleton

