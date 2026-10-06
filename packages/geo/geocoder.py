"""
TenderWatch Geocoder Module.
Provides OpenStreetMap Nominatim integration for translating tender location strings
into GPS bounding boxes and coordinates.
"""
import logging
from typing import List, Dict, Any, Optional
import httpx

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

def geocode_location_text(
    text: str,
    country: str = "India",
    limit: int = 5,
    timeout_sec: float = 8.0
) -> List[Dict[str, Any]]:
    """
    Queries Nominatim to find candidate latitude/longitude coordinates for a place name.
    """
    if not text or not text.strip():
        return []

    query = f"{text.strip()}, {country}" if country else text.strip()
    params = {
        "q": query,
        "format": "json",
        "limit": limit,
        "addressdetails": 1
    }
    headers = {
        "User-Agent": "TenderWatch-Geospatial-Pipeline/0.1.0"
    }

    try:
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.get(NOMINATIM_URL, params=params, headers=headers)
            if resp.status_code == 200:
                results = resp.json()
                parsed = []
                for idx, r in enumerate(results):
                    parsed.append({
                        "lat": float(r["lat"]),
                        "lon": float(r["lon"]),
                        "display_name": r.get("display_name", ""),
                        "boundingbox": [float(b) for b in r.get("boundingbox", [])],
                        "osm_type": r.get("osm_type"),
                        "confidence": max(0.4, round(0.9 - (idx * 0.1), 2)),
                        "source": "nominatim"
                    })
                return parsed
            else:
                logger.warning(f"Nominatim returned HTTP {resp.status_code}: {resp.text[:100]}")
    except Exception as e:
        logger.warning(f"Geocoding request failed: {e}")

    return []
