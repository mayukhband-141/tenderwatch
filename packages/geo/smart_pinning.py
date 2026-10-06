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

def smart_corridor_scan_and_snap(
    lat: float,
    lon: float,
    project_type: str,
    tender_title: str,
    max_scan_attempts: int = 8
) -> Dict[str, Any]:
    """
    Performs smart topological snapping for civil infrastructure (dams, bridges, barrages).
    If the seed GPS falls in farmland/vegetation away from the actual water corridor,
    this scans nearby spatial corridor candidates with Gemini Vision to lock onto the actual structure.
    """
    logger.info(f"Starting smart corridor scan for '{tender_title}' ({project_type}) around ({lat}, {lon})")

    # 1. Check center point first
    zoom = 15 if project_type in ("solar_farm", "dam") else 16
    initial_patch = fetch_real_satellite_patch(lat=lat, lon=lon, zoom=zoom, width=512, height=384)
    initial_result = verify_infrastructure_with_gemini(
        image=initial_patch,
        project_type=project_type,
        tender_title=tender_title,
        lat=lat,
        lon=lon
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
            "reason": "Direct match at seed coordinates",
            "verification": initial_result
        }

    # 2. Only expand corridor scan for structures that have physical terrain requirements
    if project_type.lower() not in ("dam", "barrage", "bridge", "highway"):
        return {
            "snapped": False,
            "original_lat": lat,
            "original_lon": lon,
            "final_lat": lat,
            "final_lon": lon,
            "offset_meters": 0.0,
            "reason": f"No structure detected at seed coordinates ({project_type})",
            "verification": initial_result
        }

    # 3. For dams, barrages and bridges, test candidate offsets in the corridor
    # Priority for river structures: regional corridor 3.5km, local 2.0km, outer 5.0km
    candidates = generate_corridor_candidates(lat, lon, project_type, radii_km=[3.6, 2.0, 5.0])

    # Filter out seed point since we already checked it
    offset_candidates = [c for c in candidates if c[2] != "Seed Origin"][:max_scan_attempts]

    for cand_lat, cand_lon, label in offset_candidates:
        logger.info(f"Scanning candidate {label}: ({cand_lat}, {cand_lon})")
        cand_patch = fetch_real_satellite_patch(lat=cand_lat, lon=cand_lon, zoom=zoom, width=512, height=384)
        if not cand_patch:
            continue

        cand_result = verify_infrastructure_with_gemini(
            image=cand_patch,
            project_type=project_type,
            tender_title=tender_title,
            lat=cand_lat,
            lon=cand_lon
        )

        if cand_result.get("structure_detected"):
            dist_m = haversine_distance_meters(lat, lon, cand_lat, cand_lon)
            logger.info(f"Smart snap SUCCESS! Found {cand_result.get('structure_type')} at ({cand_lat}, {cand_lon}), offset: {dist_m:.0f}m")
            return {
                "snapped": True,
                "original_lat": lat,
                "original_lon": lon,
                "final_lat": cand_lat,
                "final_lon": cand_lon,
                "offset_meters": round(dist_m, 1),
                "offset_km": round(dist_m / 1000.0, 2),
                "reason": f"Topological water corridor snap: {project_type.capitalize()} located along river basin ({label})",
                "verification": cand_result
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
        "verification": initial_result
    }
