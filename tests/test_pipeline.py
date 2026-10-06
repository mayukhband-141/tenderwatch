import os
import sys
import pytest
from fastapi.testclient import TestClient

# Ensure root dir is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from apps.api.main import app
from apps.api.database import Base, engine

client = TestClient(app)

def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "tenderwatch-api"

def test_dashboard_route():
    response = client.get("/")
    assert response.status_code == 200
    assert "TenderWatch" in response.text

def test_seed_benchmark_tenders():
    response = client.post("/api/seed")
    assert response.status_code == 200
    data = response.json()
    assert len(data["seeded_tenders"]) >= 5

def test_list_tenders():
    response = client.get("/api/tenders")
    assert response.status_code == 200
    tenders = response.json()
    assert len(tenders) >= 5
    
    # Check bridge tender
    bridge_tender = next((
        t for t in tenders 
        if any(p.get("project_type") == "bridge" for p in t.get("projects", []))
    ), None)
    assert bridge_tender is not None
    assert "Ganga" in bridge_tender["title"]
    assert len(bridge_tender["locations"]) > 0

def test_project_search_area():
    # Tender 1 is the 6-Lane Cable-Stayed Ganga Bridge
    response = client.get("/api/tenders/1/search-area")
    assert response.status_code == 200
    data = response.json()
    assert data["project_type"] == "bridge"
    assert data["buffer_meters"] == 2500.0
    assert len(data["bounding_box"]) == 4
    assert data["center"]["lat"] > 0

def test_satellite_imagery_search():
    response = client.post("/api/tenders/1/imagery/search", json={
        "tender_id": 1,
        "max_cloud_cover": 25.0
    })
    assert response.status_code == 200
    data = response.json()
    assert data["total_scenes_found"] > 0
    assert "before" in data["phases"]
    assert "during" in data["phases"]
    assert "after" in data["phases"]

def test_verification_pipeline_run():
    response = client.post("/api/tenders/1/verification-runs")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["scores"] is not None
    assert data["scores"]["overall_score"] > 0.0
    assert data["scores"]["verdict"] in [
        "CONSISTENT", "LIKELY CONSISTENT", "INCONCLUSIVE", "POTENTIAL MISMATCH"
    ]
    # Check Section 17 Claim, Observation, Inference separation
    evidence = data["evidence"]
    assert len(evidence) >= 3
    evidence_types = [e["type"] for e in evidence]
    assert "CLAIM" in evidence_types
    assert "OBSERVATION" in evidence_types
    assert "INFERENCE" in evidence_types

if __name__ == "__main__":
    pytest.main(["-v", __file__])
