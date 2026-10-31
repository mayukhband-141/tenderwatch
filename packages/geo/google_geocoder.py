"""
packages/geo/google_geocoder.py
===============================
Google Maps Platform Geocoding Provider with Nominatim Fallback.

Design & Compliance:
1. Provider interface: Google first when ENABLE_GOOGLE_GEOCODING=true,
   Nominatim as fallback and as the default.
2. Subject to hard daily call cap (GOOGLE_MAPS_DAILY_CAP_GEOCODING, default 50).
3. If Google is disabled, lacks an API key, reaches daily cap, or errors:
   fails closed seamlessly to Nominatim OpenStreetMap geocoding.
4. Google geocoding results strictly used to resolve coordinate candidates.
"""

import os
import logging
from typing import List, Dict, Any, Optional
import httpx

from packages.geo.google_maps_client import (
    ENABLE_GOOGLE_GEOCODING,
    _get_api_key,
    _check_and_increment_cap
)
from packages.geo.geocoder import geocode_location_text as geocode_nominatim

logger = logging.getLogger("tenderwatch.google_geocoder")

GOOGLE_GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


def geocode_google(
    text: str,
    country: str = "India",
    timeout_sec: float = 6.0,
    client: Optional[httpx.Client] = None
) -> Optional[List[Dict[str, Any]]]:
    """
    Queries Google Geocoding API for candidate coordinates.
    Returns None if disabled, over cap, or unconfigured (triggering fallback).
    """
    if not ENABLE_GOOGLE_GEOCODING:
        return None

    api_key = _get_api_key()
    if not api_key:
        return None

    allowed, count, cap = _check_and_increment_cap("geocoding")
    if not allowed:
        logger.warning(f"Google Geocoding daily cap ({cap}) exceeded. Failing closed to Nominatim.")
        return None

    query = f"{text.strip()}, {country}" if country else text.strip()
    params = {
        "address": query,
        "key": api_key
    }

    try:
        http_c = client or httpx.Client(timeout=timeout_sec)
        close_c = client is None
        try:
            resp = http_c.get(GOOGLE_GEOCODE_URL, params=params)
            if resp.status_code == 200:
                data = resp.json()
                status = data.get("status")
                if status == "OK":
                    results = data.get("results", [])
                    parsed = []
                    for idx, r in enumerate(results):
                        geom = r.get("geometry", {})
                        loc = geom.get("location", {})
                        lat = loc.get("lat")
                        lng = loc.get("lng")
                        if lat is not None and lng is not None:
                            vp = geom.get("viewport", {})
                            ne = vp.get("northeast", {})
                            sw = vp.get("southwest", {})
                            bbox = [sw.get("lat", lat), ne.get("lat", lat), sw.get("lng", lng), ne.get("lng", lng)]

                            parsed.append({
                                "lat": float(lat),
                                "lon": float(lng),
                                "display_name": r.get("formatted_address", ""),
                                "boundingbox": bbox,
                                "osm_type": r.get("types", ["google_geocode"])[0],
                                "confidence": max(0.5, round(0.95 - (idx * 0.1), 2)),
                                "source": "google_maps"
                            })
                    return parsed
                elif status in ("ZERO_RESULTS", "OVER_DAILY_LIMIT", "OVER_QUERY_LIMIT", "REQUEST_DENIED"):
                    logger.warning(f"Google Geocoding status: {status}")
                    return None
            else:
                logger.warning(f"Google Geocoding returned HTTP {resp.status_code}")
                return None
        finally:
            if close_c:
                http_c.close()
    except Exception as e:
        logger.warning(f"Google geocoding error: {e}")
        return None


def geocode_location_with_fallback(
    text: str,
    country: str = "India",
    limit: int = 5,
    timeout_sec: float = 8.0,
    client: Optional[httpx.Client] = None
) -> List[Dict[str, Any]]:
    """
    Main Geocoding entry point with resilient fallback hierarchy:
    1. Attempts Google Geocoding if ENABLE_GOOGLE_GEOCODING=true and within daily cap.
    2. Falls back seamlessly to Nominatim OpenStreetMap if Google is disabled,
       unconfigured, rate-limited, or returns no results.
    """
    if not text or not text.strip():
        return []

    # 1. Try Google if enabled
    if ENABLE_GOOGLE_GEOCODING:
        google_res = geocode_google(text, country=country, timeout_sec=timeout_sec, client=client)
        if google_res:
            return google_res[:limit]

    # 2. Resilient fallback to Nominatim
    return geocode_nominatim(text, country=country, limit=limit, timeout_sec=timeout_sec)

