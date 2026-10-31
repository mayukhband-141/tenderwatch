"""
packages/geo/google_maps_client.py
==================================
Google Maps Platform Integration for TenderWatch Human Evidence Layer.

STRICT COMPLIANCE RULES:
1. Google imagery is for the human auditor to LOOK at in the browser.
2. NEVER save Google imagery to disk, never cache it, never export it into dossiers.
3. NEVER pass Google imagery to Gemini, computer vision, or any ML model.
4. Backend proxies thumbnails directly to browser in memory without disk persistence.
5. Store ONLY our own derived metadata (e.g. capture date, coverage status).
6. Every API call is behind a config flag (OFF by default), triggered strictly by explicit user action.
7. Subject to hard daily call caps that fail closed.
8. API key strictly from GOOGLE_MAPS_API_KEY environment variable.
"""

import os
import math
import logging
from datetime import datetime, date
from typing import Dict, Any, Optional, Tuple
from collections import deque
import httpx

logger = logging.getLogger("tenderwatch.google_maps")

# ==============================================================================
# Configuration Flags & Limits (All OFF by default)
# ==============================================================================
ENABLE_GOOGLE_STREETVIEW: bool = os.getenv("ENABLE_GOOGLE_STREETVIEW", "false").lower() == "true"
ENABLE_GOOGLE_ELEVATION: bool = os.getenv("ENABLE_GOOGLE_ELEVATION", "false").lower() == "true"
ENABLE_GOOGLE_GEOCODING: bool = os.getenv("ENABLE_GOOGLE_GEOCODING", "false").lower() == "true"
ENABLE_GOOGLE_STATIC_MAPS: bool = os.getenv("ENABLE_GOOGLE_STATIC_MAPS", "false").lower() == "true"
ENABLE_GOOGLE_SATELLITE_BASEMAP: bool = os.getenv("ENABLE_GOOGLE_SATELLITE_BASEMAP", "false").lower() == "true"

# Hard Daily Call Caps (fails closed when reached)
DAILY_CAPS: Dict[str, int] = {
    "streetview_metadata": int(os.getenv("GOOGLE_MAPS_DAILY_CAP_STREETVIEW_META", "50")),
    "streetview_thumbnail": int(os.getenv("GOOGLE_MAPS_DAILY_CAP_STREETVIEW_THUMB", "30")),
    "elevation": int(os.getenv("GOOGLE_MAPS_DAILY_CAP_ELEVATION", "100")),
    "geocoding": int(os.getenv("GOOGLE_MAPS_DAILY_CAP_GEOCODING", "50")),
    "static_maps": int(os.getenv("GOOGLE_MAPS_DAILY_CAP_STATIC_MAPS", "30")),
}

# In-memory call records: { api_name: [timestamp_float, ...] }
_daily_call_log: Dict[str, deque] = {
    api: deque(maxlen=500) for api in DAILY_CAPS
}
_current_day: date = datetime.utcnow().date()


def _get_api_key() -> Optional[str]:
    """Retrieves Google Maps Platform API key from environment variable."""
    return os.getenv("GOOGLE_MAPS_API_KEY") or None


def _check_and_increment_cap(api_name: str) -> Tuple[bool, int, int]:
    """
    Checks if daily cap is exceeded for a given Google API.
    Fails closed. Returns (allowed, current_count, max_cap).
    """
    global _current_day
    today = datetime.utcnow().date()
    if today != _current_day:
        for q in _daily_call_log.values():
            q.clear()
        _current_day = today

    cap = DAILY_CAPS.get(api_name, 50)
    q = _daily_call_log.setdefault(api_name, deque(maxlen=500))
    current_count = len(q)

    if current_count >= cap:
        logger.warning(
            f"[GoogleMaps] Daily cap of {cap} reached for {api_name}. Failing closed."
        )
        return False, current_count, cap

    q.append(datetime.utcnow().timestamp())
    return True, len(q), cap


def get_google_maps_usage_summary() -> Dict[str, Any]:
    """Returns aggregated Google Maps Platform usage stats and daily cap limits."""
    today = datetime.utcnow().date()
    stats = {}
    for api, cap in DAILY_CAPS.items():
        count = len(_daily_call_log.get(api, []))
        stats[api] = {
            "calls_today": count,
            "daily_cap": cap,
            "remaining": max(0, cap - count),
            "cap_reached": count >= cap,
        }
    return {
        "date_utc": str(today),
        "api_key_configured": bool(_get_api_key()),
        "flags": {
            "streetview": ENABLE_GOOGLE_STREETVIEW,
            "elevation": ENABLE_GOOGLE_ELEVATION,
            "geocoding": ENABLE_GOOGLE_GEOCODING,
            "static_maps": ENABLE_GOOGLE_STATIC_MAPS,
            "satellite_basemap": ENABLE_GOOGLE_SATELLITE_BASEMAP,
        },
        "endpoints": stats,
    }


def reset_google_maps_usage_for_tests():
    """Resets call counters for unit testing."""
    for q in _daily_call_log.values():
        q.clear()


# ==============================================================================
# Geodetic Math: Forward Azimuth / Bearing Computation
# ==============================================================================
def compute_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Computes the initial bearing (forward azimuth in degrees [0, 360))
    from point 1 (lat1, lon1) to point 2 (lat2, lon2).
    Used to point the Street View camera toward the pin from the road.
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_lambda = math.radians(lon2 - lon1)

    y = math.sin(delta_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(delta_lambda)

    bearing_deg = math.degrees(math.atan2(y, x))
    return round((bearing_deg + 360.0) % 360.0, 1)


# ==============================================================================
# Street View Metadata & Thumbnail Proxy (Human Review Only)
# ==============================================================================
def get_street_view_metadata(
    lat: float,
    lon: float,
    radius_m: int = 250,
    client: Optional[httpx.Client] = None
) -> Dict[str, Any]:
    """
    Checks Street View coverage and capture date for a coordinate.
    Strict compliance:
    - Never requests imagery if coverage does not exist.
    - If status != 'OK', returns coverage: 'none'.
    - Stores only derived metadata (date, pano coordinates, bearing).
    """
    if not ENABLE_GOOGLE_STREETVIEW:
        return {
            "coverage": "disabled_by_config",
            "status": "DISABLED",
            "message": "Google Street View is disabled by configuration (ENABLE_GOOGLE_STREETVIEW=false).",
            "audit_note": "Street View check skipped (feature flag disabled)."
        }

    api_key = _get_api_key()
    if not api_key:
        return {
            "coverage": "none",
            "status": "NO_API_KEY",
            "message": "GOOGLE_MAPS_API_KEY not configured.",
            "audit_note": "Street View check skipped (missing API key)."
        }

    allowed, current, cap = _check_and_increment_cap("streetview_metadata")
    if not allowed:
        return {
            "coverage": "none",
            "status": "DAILY_CAP_EXCEEDED",
            "message": f"Daily Street View metadata cap ({cap}) exceeded. Failing closed.",
            "audit_note": "Street View check omitted due to daily safety quota limit."
        }

    url = "https://maps.googleapis.com/maps/api/streetview/metadata"
    params = {
        "location": f"{lat},{lon}",
        "radius": radius_m,
        "key": api_key
    }

    try:
        http_client = client or httpx.Client(timeout=8.0)
        close_client = client is None
        try:
            resp = http_client.get(url, params=params)
            if resp.status_code != 200:
                logger.warning(f"Street View metadata returned HTTP {resp.status_code}")
                return {
                    "coverage": "none",
                    "status": "HTTP_ERROR",
                    "status_code": resp.status_code,
                    "audit_note": f"Street View metadata query returned HTTP {resp.status_code}."
                }

            data = resp.json()
            api_status = data.get("status", "UNKNOWN")

            if api_status != "OK":
                return {
                    "coverage": "none",
                    "status": api_status,
                    "message": f"No street-level imagery available within {radius_m}m.",
                    "audit_note": f"No Street View coverage within {radius_m}m radius."
                }

            # Coverage OK: compute approach angle bearing from pano to target pin
            pano_loc = data.get("location", {})
            pano_lat = pano_loc.get("lat", lat)
            pano_lon = pano_loc.get("lng", lon)
            heading_to_pin = compute_bearing(pano_lat, pano_lon, lat, lon)

            capture_date = data.get("date") or "Unknown"
            pano_id = data.get("pano_id")

            return {
                "coverage": "available",
                "status": "OK",
                "capture_date": capture_date,
                "pano_lat": pano_lat,
                "pano_lon": pano_lon,
                "bearing_to_pin_deg": heading_to_pin,
                "pano_id": pano_id,
                "copyright": data.get("copyright", "Google"),
                "audit_note": (
                    f"Street View coverage confirmed (Capture date: {capture_date}, "
                    f"camera approach bearing: {heading_to_pin}°). For human review only."
                )
            }
        finally:
            if close_client:
                http_client.close()

    except Exception as e:
        logger.warning(f"Failed to query Street View metadata: {e}")
        return {
            "coverage": "none",
            "status": "ERROR",
            "error": str(e),
            "audit_note": f"Street View metadata lookup encountered error: {e}"
        }


def fetch_street_view_thumbnail_in_memory(
    pano_lat: float,
    pano_lon: float,
    heading_deg: float,
    pitch_deg: float = 0.0,
    fov_deg: int = 90,
    width: int = 400,
    height: int = 300,
    client: Optional[httpx.Client] = None
) -> Tuple[Optional[bytes], str]:
    """
    Fetches a static Street View thumbnail directly into memory.
    STRICT COMPLIANCE:
    - Never written to disk.
    - Never cached.
    - Streamed directly to browser response.
    Returns (image_bytes, content_type).
    """
    if not ENABLE_GOOGLE_STREETVIEW:
        return None, "Google Street View disabled by configuration."

    api_key = _get_api_key()
    if not api_key:
        return None, "GOOGLE_MAPS_API_KEY not configured."

    allowed, current, cap = _check_and_increment_cap("streetview_thumbnail")
    if not allowed:
        return None, f"Daily Street View thumbnail cap ({cap}) exceeded."

    url = "https://maps.googleapis.com/maps/api/streetview"
    params = {
        "size": f"{width}x{height}",
        "location": f"{pano_lat},{pano_lon}",
        "heading": round(heading_deg, 1),
        "pitch": round(pitch_deg, 1),
        "fov": fov_deg,
        "key": api_key
    }

    try:
        http_client = client or httpx.Client(timeout=10.0)
        close_client = client is None
        try:
            resp = http_client.get(url, params=params)
            if resp.status_code == 200 and resp.content:
                return resp.content, "image/jpeg"
            return None, f"HTTP {resp.status_code}: {resp.text[:100]}"
        finally:
            if close_client:
                http_client.close()
    except Exception as e:
        return None, str(e)


def fetch_static_map_thumbnail_in_memory(
    lat: float,
    lon: float,
    zoom: int = 16,
    maptype: str = "satellite",
    width: int = 400,
    height: int = 300,
    client: Optional[httpx.Client] = None
) -> Tuple[Optional[bytes], str]:
    """
    Fetches a Google Static Maps satellite thumbnail directly into memory.
    STRICT COMPLIANCE:
    - Never written to disk.
    - Never cached.
    - Streamed directly to browser response.
    Returns (image_bytes, content_type).
    """
    if not ENABLE_GOOGLE_STATIC_MAPS:
        return None, "Google Static Maps disabled by configuration."

    api_key = _get_api_key()
    if not api_key:
        return None, "GOOGLE_MAPS_API_KEY not configured."

    allowed, current, cap = _check_and_increment_cap("static_maps")
    if not allowed:
        return None, f"Daily Static Maps cap ({cap}) exceeded."

    url = "https://maps.googleapis.com/maps/api/staticmap"
    params = {
        "center": f"{lat},{lon}",
        "zoom": zoom,
        "size": f"{width}x{height}",
        "maptype": maptype,
        "markers": f"color:red|{lat},{lon}",
        "key": api_key
    }

    try:
        http_client = client or httpx.Client(timeout=10.0)
        close_client = client is None
        try:
            resp = http_client.get(url, params=params)
            if resp.status_code == 200 and resp.content:
                return resp.content, "image/png"
            return None, f"HTTP {resp.status_code}: {resp.text[:100]}"
        finally:
            if close_client:
                http_client.close()
    except Exception as e:
        return None, str(e)

