# TenderWatch Operations Runbook

## 1. Environment Variables & Credentials
Google Maps Platform integrations are strictly optional and disabled by default. All credentials must be specified via environment variables and never checked into source control:

```bash
# Google Maps Platform (Optional Human Evidence Layer)
GOOGLE_MAPS_API_KEY=""                      # Secret API key
ENABLE_GOOGLE_STREETVIEW=false              # Master flag for Street View
ENABLE_GOOGLE_ELEVATION=false               # Master flag for Maps Elevation
ENABLE_GOOGLE_GEOCODING=false               # Master flag for Google Geocoding
ENABLE_GOOGLE_STATIC_MAPS=false             # Master flag for Static Maps
ENABLE_GOOGLE_SATELLITE_BASEMAP=false       # Master flag for Satellite Basemap

# Hard Daily Safety Caps (Fails Closed When Exceeded)
GOOGLE_MAPS_DAILY_CAP_STREETVIEW_META=50    # Max metadata lookups per day
GOOGLE_MAPS_DAILY_CAP_STREETVIEW_THUMB=30   # Max thumbnail proxies per day
GOOGLE_MAPS_DAILY_CAP_ELEVATION=100         # Max elevation points per day
GOOGLE_MAPS_DAILY_CAP_GEOCODING=50          # Max geocoding queries per day
GOOGLE_MAPS_DAILY_CAP_STATIC_MAPS=30        # Max static map proxies per day
```

## 2. Monitoring & Usage Auditing
To inspect live daily quota consumption and cost control across both Gemini and Google Maps Platform:
- Endpoint: `GET /debug/usage`
- Sample response payload:
```json
{
  "total_calls": 12,
  "estimated_cost_usd": 0.0015,
  "google_maps_platform": {
    "date_utc": "2026-10-31",
    "api_key_configured": true,
    "flags": {
      "streetview": false,
      "elevation": false,
      "geocoding": false,
      "static_maps": false
    },
    "endpoints": {
      "streetview_metadata": {"calls_today": 0, "daily_cap": 50, "remaining": 50, "cap_reached": false},
      "streetview_thumbnail": {"calls_today": 0, "daily_cap": 30, "remaining": 30, "cap_reached": false},
      "elevation": {"calls_today": 0, "daily_cap": 100, "remaining": 100, "cap_reached": false},
      "geocoding": {"calls_today": 0, "daily_cap": 50, "remaining": 50, "cap_reached": false},
      "static_maps": {"calls_today": 0, "daily_cap": 30, "remaining": 30, "cap_reached": false}
    }
  }
}
```

## 3. Operational Guarantees & Fail-Closed Hierarchy
- If Google Geocoding fails or reaches daily quota: falls back seamlessly to OpenStreetMap Nominatim.
- If Google Elevation fails or reaches quota: falls back cleanly to free Open-Elevation / local DEM.
- If Street View lacks coverage: returns `coverage: none` without fetching imagery.

