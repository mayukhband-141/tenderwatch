import math
import logging
from typing import Dict, Any, Optional, Tuple, List
from PIL import Image

from packages.geo.satellite_tile_fetcher import fetch_real_satellite_patch
from packages.cv.structure_verifier import verify_infrastructure_with_gemini

logger = logging.getLogger("tenderwatch.smart_pinning")

def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great-circle distance between two GPS coordinates in meters."""
    R = 6371000.0  # Earth radius in meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c

def generate_corridor_candidates(
    lat: float,
    lon: float,
    project_type: str,
    radii_km: List[float] = [1.8, 3.5]
) -> List[Tuple[float, float, str]]:
    """
    Generates intelligent spatial corridor candidate coordinates around a seed point.
    For dams and barrages, rivers in India typically run E/NE/SE or W/SW/NW.
    We test cardinal and diagonal offsets at given radii.
    """
    candidates = []
    # 1. Immediate seed
    candidates.append((lat, lon, "Seed Origin"))

    # Degrees conversion roughly: 1 deg lat ~ 111 km, 1 deg lon ~ 111 km * cos(lat)
    km_per_lat = 111.0
    km_per_lon = 111.0 * math.cos(math.radians(lat))

    # Priority bearings for river basins and infrastructure corridors:
    # ENE (60°), NE (45°), E (90°), NNE (30°), ESE (120°), N (0°), NW (315°), SE (135°), W (270°)
    bearings_deg = [60, 45, 90, 75, 30, 120, 0, 315, 135, 225, 270]

    for r_km in radii_km:
        for angle in bearings_deg:
            rad = math.radians(angle)
            d_lat = (r_km * math.cos(rad)) / km_per_lat
            d_lon = (r_km * math.sin(rad)) / km_per_lon
            name = f"Corridor {angle}° @ {r_km:.1f}km"
            candidates.append((round(lat + d_lat, 5), round(lon + d_lon, 5), name))

    return candidates

from packages.geo.topological_gate import score_candidate_pin_topology
from packages.geo.pin_snapping_ladder import evaluate_pin_ladder, get_snapping_candidates

def smart_corridor_scan_and_snap(
    lat: float,
    lon: float,
    project_type: str,
    tender_title: str,
    max_scan_attempts: int = 8,
    claims_spec: Optional[Dict[str, Any]] = None,
    use_vision_model: bool = False
) -> Dict[str, Any]:
    """
    Performs multi-tier pin snapping:
      Tier (a): Overpass candidates (bridge=yes ways matched by name, obstacle intersections)
      Tier (b): Local patch classifier stub
      Tier (c): Local corridor vector scan evaluated against cheap topological gate
    Gemini is only invoked if explicitly requested (use_vision_model=True).
    """
    logger.info(f"Starting pin snapping ladder for '{tender_title}' ({project_type}) around ({lat}, {lon})")

    spec = claims_spec or {
        "type": project_type,
        "subtype": "general",
        "crosses": {"kind": "river" if project_type in ("dam", "barrage", "bridge") else "none"}
    }
    topo_eval = score_candidate_pin_topology(lat, lon, spec)

    # 1. Check Tier (a) Overpass snapping candidates first (cheap, free, no vision cost)
    ladder_result = evaluate_pin_ladder(lat, lon, spec)
    if ladder_result.get("snapped"):
        s_lat = ladder_result["lat"]
        s_lon = ladder_result["lon"]
        dist_m = ladder_result["offset_meters"]
        topo_snap = score_candidate_pin_topology(s_lat, s_lon, spec)
        logger.info(f"Pin snapped via {ladder_result['method']}: offset {dist_m:.0f}m")
        return {
            "snapped": True,
            "original_lat": lat,
            "original_lon": lon,
            "final_lat": s_lat,
            "final_lon": s_lon,
            "offset_meters": round(dist_m, 1),
            "offset_km": round(dist_m / 1000.0, 2),
            "reason": ladder_result["reason"],
            "verification": {"structure_detected": True, "method": ladder_result["method"]},
            "topology": topo_snap,
            "snapping_tier": ladder_result["method"]
        }

    # 2. Check center point with vision only if explicitly authorized
    initial_result = {"structure_detected": topo_eval.get("matches_claim", False)}
    if use_vision_model:
        zoom = 15 if project_type in ("solar_farm", "dam") else 16
        initial_patch = fetch_real_satellite_patch(lat=lat, lon=lon, zoom=zoom, width=512, height=384)
        if initial_patch:
            initial_result = verify_infrastructure_with_gemini(
                image=initial_patch,
                project_type=project_type,
                tender_title=tender_title,
                lat=lat,
                lon=lon,
                caller="explicit_verification"
            )

    if initial_result.get("structure_detected"):
        logger.info(f"Structure already confirmed at center coordinate ({lat}, {lon})")
        return {
            "snapped": False,
            "original_lat": lat,
            "original_lon": lon,
            "final_lat": lat,
            "final_lon": lon,
            "offset_meters": 0.0,
            "reason": "Direct topological match at seed coordinates",
            "verification": initial_result,
            "topology": topo_eval
        }

    # 3. Only expand corridor scan for structures that have physical terrain requirements
    if project_type.lower() not in ("dam", "barrage", "bridge", "highway"):
        return {
            "snapped": False,
            "original_lat": lat,
            "original_lon": lon,
            "final_lat": lat,
            "final_lon": lon,
            "offset_meters": 0.0,
            "reason": f"No physical corridor requirement for {project_type}",
            "verification": initial_result,
            "topology": topo_eval
        }

    # 4. For dams, barrages and bridges, scan radial corridor candidates using cheap local topology scoring
    candidates = generate_corridor_candidates(lat, lon, project_type, radii_km=[3.6, 2.0, 5.0])
    offset_candidates = [c for c in candidates if c[2] != "Seed Origin"][:max_scan_attempts]

    for cand_lat, cand_lon, label in offset_candidates:
        cand_topo = score_candidate_pin_topology(cand_lat, cand_lon, spec)
        if cand_topo.get("matches_claim") and cand_topo.get("score", 0) >= 0.85:
            dist_m = haversine_distance_meters(lat, lon, cand_lat, cand_lon)
            logger.info(f"Corridor candidate locked: ({cand_lat}, {cand_lon}), offset: {dist_m:.0f}m")
            cross_kind_label = spec.get("crosses", {}).get("kind", "corridor")
            return {
                "snapped": True,
                "original_lat": lat,
                "original_lon": lon,
                "final_lat": cand_lat,
                "final_lon": cand_lon,
                "offset_meters": round(dist_m, 1),
                "offset_km": round(dist_m / 1000.0, 2),
                "reason": f"Topological {cross_kind_label} corridor snap: {project_type.capitalize()} located along {cross_kind_label} corridor ({label})",
                "verification": {"structure_detected": True, "method": "local_corridor_topology"},
                "topology": cand_topo
            }

    # Not found within tested corridor
    return {
        "snapped": False,
        "original_lat": lat,
        "original_lon": lon,
        "final_lat": lat,
        "final_lon": lon,
        "offset_meters": 0.0,
        "reason": "Corridor scan completed without confirmed structural match",
        "verification": initial_result,
        "topology": topo_eval
    }

