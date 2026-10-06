import os
import sys
import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from apps.api.main import app
from packages.geo.search_area import calculate_search_geometry, get_buffer_radius_meters
from packages.cv.change_detection import detect_image_changes, generate_synthetic_phase_imagery
from packages.cv.scoring import calculate_verification_scores

client = TestClient(app)

def test_bhadla_solar_farm_benchmark_end_to_end():
    """
    Sprint B2 Benchmark Test: Bhadla Solar Farm (Rajasthan Desert).
    Coordinates: 27.5385°N, 71.916°E
    Timeline: Construction Jan 2019 -> Aug 2021
    Expected: Large areal dark solar grid emergence, buffer radius 2000m, verdict CONSISTENT.
    """
    # 1. Seed tenders
    seed_res = client.post("/api/seed")
    assert seed_res.status_code == 200

    # 2. Fetch Bhadla tender
    tenders_res = client.get("/api/tenders")
    assert tenders_res.status_code == 200
    tenders = tenders_res.json()
    bhadla = next((t for t in tenders if "Bhadla" in t["title"]), None)
    assert bhadla is not None, "Bhadla Solar Park tender must exist in seeded tenders"
    bhadla_id = bhadla["id"]

    # 3. Verify buffer radius is 2000m for solar_farm
    assert get_buffer_radius_meters("solar_farm") == 2000.0
    search_res = client.get(f"/api/tenders/{bhadla_id}/search-area")
    assert search_res.status_code == 200
    area_data = search_res.json()
    assert area_data["project_type"] == "solar_farm"
    assert area_data["buffer_meters"] == 2000.0
    assert abs(area_data["center"]["lat"] - 27.5385) < 0.001
    assert abs(area_data["center"]["lon"] - 71.916) < 0.001

    # 4. Search imagery phases
    img_res = client.post(f"/api/tenders/{bhadla_id}/imagery/search", json={
        "tender_id": bhadla_id,
        "max_cloud_cover": 15.0
    })
    assert img_res.status_code == 200
    phases_data = img_res.json()
    assert len(phases_data["phases"]["before"]) > 0
    assert len(phases_data["phases"]["during"]) > 0
    assert len(phases_data["phases"]["after"]) > 0

    # 5. Verify change detection on simulated solar grid
    solar_sim = generate_synthetic_phase_imagery("solar_farm", width=256, height=256)
    arr_before = np.array(solar_sim["before"])
    arr_after = np.array(solar_sim["after"])
    cv_res = detect_image_changes(arr_before, arr_after, threshold=25)
    assert cv_res["candidate_regions_count"] >= 1
    assert cv_res["change_fraction"] > 0.05

    # 6. Run verification pipeline
    run_res = client.post(f"/api/tenders/{bhadla_id}/verification-runs")
    assert run_res.status_code == 200
    run_data = run_res.json()
    assert run_data["status"] == "completed"
    assert run_data["scores"]["overall_score"] >= 0.70
    assert run_data["scores"]["verdict"] in ("CONSISTENT", "LIKELY CONSISTENT")

    # 7. Safety check: ensure 'fraud' is never in evidence or verdict
    assert "fraud" not in run_data["scores"]["verdict"].lower()
    for ev in run_data["evidence"]:
        assert "fraud" not in ev["title"].lower()
        assert "fraud" not in ev["description"].lower()
