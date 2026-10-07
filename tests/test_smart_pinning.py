import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from packages.geo.smart_pinning import haversine_distance_meters, generate_corridor_candidates
from fastapi.testclient import TestClient
from apps.api.main import app

client = TestClient(app)

def test_haversine_distance():
    # Distance between Patna and Bidupur ~ 15km
    dist = haversine_distance_meters(25.5900, 85.2800, 25.5900, 85.3800)
    assert 9000 < dist < 11000

def test_generate_corridor_candidates():
    cands = generate_corridor_candidates(18.7092, 80.0084, "dam", radii_km=[3.6])
    assert len(cands) > 1
    # Check that 60 degree bearing is included
    assert any("60°" in c[2] for c in cands)

def test_structural_memory_manager():
    from packages.cv.structural_memory import structural_memory
    priors = structural_memory.get_priors("dam")
    assert "required_environmental_traits" in priors
    assert "learned_features" in priors
    assert priors["sample_corrections_count"] >= 0

def test_structural_memory_api():
    res = client.get("/api/memory/structural")
    assert res.status_code == 200
    data = res.json()
    assert "structure_archetypes" in data
    assert "dam" in data["structure_archetypes"]


def test_repin_out_of_bounds_rejection():
    # Seed if needed
    client.post("/api/seed")
    # Tender 1 is Chenab (lat ~33.15, lon ~74.88)
    # Attempting to repin 500 km away in New Delhi (28.61, 77.20)
    res = client.post("/api/tenders/1/repin?lat=28.6139&lon=77.2090")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "rejected_out_of_bounds"
    assert "safety limit: 25 km" in data["reason"]
    assert data["offset_km"] > 25.0


def test_repin_and_revert_pin_rollback():
    client.post("/api/seed")
    # Get initial tender 1 location
    init_res = client.get("/api/tenders/1")
    init_loc = init_res.json()["locations"][0]
    orig_lat, orig_lon = init_loc["lat"], init_loc["lon"]

    # Repin within safety bounds (~2 km away)
    new_lat, new_lon = orig_lat + 0.015, orig_lon + 0.015
    res = client.post(f"/api/tenders/1/repin?lat={new_lat}&lon={new_lon}")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "repinned"
    assert data["fallback_available"] is True

    # Now execute 1-click rollback / revert
    revert_res = client.post("/api/tenders/1/revert-pin")
    assert revert_res.status_code == 200
    rev_data = revert_res.json()
    assert rev_data["status"] == "reverted"
    # Verification coordinates should match original coordinates
    assert abs(rev_data["coords"][0] - orig_lat) < 0.001
    assert abs(rev_data["coords"][1] - orig_lon) < 0.001

