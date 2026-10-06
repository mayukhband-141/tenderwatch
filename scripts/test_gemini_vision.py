import os
import json
import base64
import io
import httpx
import sys
sys.path.insert(0, ".")
from packages.geo.satellite_tile_fetcher import fetch_real_satellite_patch

def test_bridge_verification():
    # Kacchi Dargah-Bidupur bridge location
    lat = 25.5786
    lon = 85.2742
    print(f"Fetching real satellite patch at ({lat}, {lon})...")
    patch = fetch_real_satellite_patch(lat=lat, lon=lon, zoom=16, width=640, height=480)
    
    buf = io.BytesIO()
    patch.save(buf, format="JPEG", quality=90)
    b64_img = base64.b64encode(buf.getvalue()).decode("utf-8")
    print(f"Image ready: {len(b64_img)} bytes base64")

    api_key = os.getenv("GEMINI_API_KEY", "AQ.Ab8RN6LOoXQ1bMBxUUGZ247aXbSNNyfe7nAQ44YvpwdhlE4V1Q")
    
    prompt = """You are an expert satellite imagery and infrastructure verification intelligence analyst.
Analyze this high-resolution satellite imagery patch.
The user is verifying a government infrastructure tender claiming construction of the 6-lane 'Kacchi Dargah - Bidupur Bridge' across the Ganga River at these coordinates.

Carefully examine the image for:
1. Water body / river channels
2. Bridge pylons, piers, deck segments, ramps, or cable-stayed towers
3. Construction earthworks, staging barges, or linear infrastructure spans
4. Whether the claimed structure is genuinely visible or if it is empty landscape/farmland/water without any bridge.

Respond ONLY with valid JSON in this exact schema:
{
  "structure_detected": true,
  "structure_type": "bridge",
  "confidence_score": 0.85,
  "completion_status": "under_construction",
  "visual_evidence": "Clear description of observed physical structures and ground features in the image",
  "structural_features": ["piers", "deck spans", "embankment"],
  "bounding_box_percent": {"ymin": 10, "xmin": 20, "ymax": 80, "xmax": 75},
  "audit_conclusion": "One sentence summary of whether satellite evidence confirms the tender claim"
}
"""

    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}
            ]
        }],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.1
        }
    }

    models_to_try = ["gemini-flash-lite-latest", "gemini-3.8-flash", "gemini-flash-latest"]
    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        print(f"Calling {model}...")
        try:
            res = httpx.post(url, json=payload, timeout=30.0)
            print(f"Status: {res.status_code}")
            if res.status_code == 200:
                data = res.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                print("Result:")
                print(text)
                return json.loads(text)
            else:
                print(f"Error {res.status_code}: {res.text[:200]}")
        except Exception as e:
            print(f"Request failed: {e}")

def test_solar_verification():
    lat = 27.5385
    lon = 71.9160
    print(f"\nFetching real satellite patch for Bhadla Solar Park at ({lat}, {lon})...")
    patch = fetch_real_satellite_patch(lat=lat, lon=lon, zoom=15, width=640, height=480)
    buf = io.BytesIO()
    patch.save(buf, format="JPEG", quality=90)
    b64_img = base64.b64encode(buf.getvalue()).decode("utf-8")

    api_key = os.getenv("GEMINI_API_KEY", "AQ.Ab8RN6LOoXQ1bMBxUUGZ247aXbSNNyfe7nAQ44YvpwdhlE4V1Q")
    prompt = """You are an expert satellite imagery and infrastructure analyst.
Analyze this high-resolution satellite imagery patch.
The user is verifying a government tender claiming construction of the 500MW Bhadla Solar Park in Rajasthan.
Respond ONLY with valid JSON in this schema:
{
  "structure_detected": true/false,
  "structure_type": "solar_farm" / "none" / other,
  "confidence_score": 0.0 to 1.0,
  "completion_status": "completed" / "under_construction" / "not_started",
  "visual_evidence": "Clear description of observed features",
  "structural_features": ["solar arrays", "inverter stations", "access roads"],
  "audit_conclusion": "One sentence summary"
}
"""
    payload = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}]}],
        "generationConfig": {"response_mime_type": "application/json", "temperature": 0.1}
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}"
    res = httpx.post(url, json=payload, timeout=30.0)
    print("Status:", res.status_code)
    if res.status_code == 200:
        print(res.json()["candidates"][0]["content"]["parts"][0]["text"])

if __name__ == "__main__":
    test_bridge_verification()
    test_solar_verification()
