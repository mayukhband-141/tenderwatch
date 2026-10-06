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
