import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from apps.api.main import app
from packages.cv.gemini_call_logger import (
    compute_gemini_cache_key,
    log_gemini_call,
    get_gemini_usage_summary,
    clear_gemini_usage_history,
    save_cached_gemini_response,
    get_cached_gemini_response
)
from packages.cv.structure_verifier import verify_infrastructure_with_gemini
from packages.geo.pin_snapping_ladder import (
    LocalBridgePatchClassifierStub,
    get_snapping_candidates,
    evaluate_pin_ladder
)

client = TestClient(app)

def setup_function():
    clear_gemini_usage_history()

def test_gemini_cache_key_and_storage():
    tile_bytes = b"fake_satellite_png_bytes_123"
    prompt = "Look for bridge"
    model = "gemini-flash-lite-latest"
    key1 = compute_gemini_cache_key(tile_bytes, 16, prompt, model)
    key2 = compute_gemini_cache_key(tile_bytes, 16, prompt, model)
    assert key1 == key2
    assert len(key1) == 64

    # Test disk cache round-trip
    payload = {"structure_detected": True, "model_used": model}
    save_cached_gemini_response(key1, payload)
    cached = get_cached_gemini_response(key1)
    assert cached is not None
    assert cached["structure_detected"] is True


def test_gemini_call_logger_and_usage_summary():
    clear_gemini_usage_history()
    log_gemini_call(
        caller="explicit_verification",
        tile_hash="abc12345",
        model="gemini-flash-lite-latest",
        prompt_tokens=150,
        candidate_tokens=50,
        cached=False,
        latency_ms=230.5
    )
    log_gemini_call(
        caller="explicit_verification",
        tile_hash="abc12345",
        model="gemini-flash-lite-latest",
        prompt_tokens=150,
        candidate_tokens=50,
        cached=True,
        latency_ms=1.0
    )

    summary = get_gemini_usage_summary()
    assert summary["total_calls"] == 2
    assert summary["cache_hits"] == 1
    assert summary["api_calls"] == 1
    assert summary["cache_hit_rate_pct"] == 50.0
    assert summary["total_tokens"] == 400
    assert summary["estimated_cost_usd"] > 0.0

    # API endpoint check
    res = client.get("/debug/usage")
    assert res.status_code == 200
    data = res.json()
    assert data["total_calls"] == 2
    assert "calls_by_model" in data


def test_gemini_caller_guard_blocks_render_calls():
    # Attempt to call verify with caller="render"
    img = Image.new("RGB", (600, 600), (40, 50, 60))
    res = verify_infrastructure_with_gemini(
        image=img,
        project_type="bridge",
        tender_title="Test Bridge",
        lat=25.5,
        lon=85.5,
        caller="render"
    )
    assert res["model_used"] == "blocked_render_call"
    assert res["structure_detected"] is False
    assert "disabled on render" in res["visual_evidence"]


def test_local_bridge_patch_classifier_stub():
    classifier = LocalBridgePatchClassifierStub()
    pred = classifier.predict(None, 25.6, 85.1)
    assert pred["bridge_detected"] is False
    assert pred["status"] == "stub_not_trained"
    assert "stub" in pred["model_name"]


def test_pin_snapping_ladder_tier_a_overpass_candidates():
    mock_elements = [
        {
            "tags": {"bridge": "yes", "name": "Gandhi Setu Bridge"},
            "geometry": [
                {"lat": 25.6100, "lon": 85.2000},
                {"lat": 25.6150, "lon": 85.2050}
            ]
        },
        {
            "tags": {"highway": "primary", "name": "NH-31"},
            "geometry": [
                {"lat": 25.6050, "lon": 85.2010},
                {"lat": 25.6055, "lon": 85.2015}
            ]
        },
        {
            "tags": {"waterway": "river", "name": "Ganga River"},
            "geometry": [
                {"lat": 25.6051, "lon": 85.2011},
                {"lat": 25.6058, "lon": 85.2018}
            ]
        }
    ]
    claims = {
        "type": "bridge",
        "subtype": "bridge",
        "crosses": {"kind": "river", "name": "Gandhi Setu"}
    }
    cands = get_snapping_candidates(25.6000, 85.2000, claims, mock_elements=mock_elements)
    assert len(cands) >= 1
    best = cands[0]
    assert best["tier"] == "tier_a_overpass_bridge_way"
    assert "Gandhi Setu" in best["feature_name"]
    assert best["score"] >= 0.90


def test_repin_logs_to_review_table_without_training():
    client.post("/api/seed")
    # Get initial tender 1 location
    init_res = client.get("/api/tenders/1")
    init_loc = init_res.json()["locations"][0]
    orig_lat, orig_lon = init_loc["lat"], init_loc["lon"]

    # Repin within safe bounds (~1.8 km away)
    new_lat, new_lon = orig_lat + 0.015, orig_lon + 0.015
    res = client.post(f"/api/tenders/1/repin?lat={new_lat}&lon={new_lon}")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "repinned"
    assert data["review_logged"] is True
    assert data["fine_tuned"] is False # Strictly not admitted to training

    # Check reviews endpoint
    rev_res = client.get("/api/pins/reviews")
    assert rev_res.status_code == 200
    reviews = rev_res.json()
    assert len(reviews) > 0
    latest = reviews[0]
    assert latest["status"] == "pending_review"
    assert latest["tender_id"] == 1
