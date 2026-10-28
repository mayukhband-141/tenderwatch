"""
tests/test_validation_hud_and_street_level.py

Unit tests for Phase 7: Validation HUD Card, Street-Level Imagery Cross-Check,
and Defensible Verification Synthesis.
Ensures:
1. Mapillary / street-level ground cross-check query and defensible audit notes.
2. Haversine distance calculations for street photography frame proximity.
3. Validation HUD card contains explicit error margins (+/-) on all physical dimensions.
4. Defensibility compliance: No accusations of "fraud" or "ghost project".
5. FastAPI GET /api/tenders/{id}/street-level endpoint correctness.
6. FastAPI GET /api/tenders/{id}/validation-hud endpoint correctness.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from datetime import date
from fastapi.testclient import TestClient

from apps.api.main import app
from packages.geo.street_level_verifier import (
    query_street_level_imagery,
    haversine_distance_m
)
from packages.audit.validation_hud import build_validation_hud_card

client = TestClient(app)


def test_street_level_verifier_offline_fallback():
    """Verifies street-level ground check returns structured metadata and defensible notes."""
    res = query_street_level_imagery(lat=27.5385, lon=71.9160, radius_m=200.0)

    assert "available" in res
    assert "provider" in res
    assert "radius_m" in res
    assert "ground_truth_status" in res
    assert "audit_note" in res
    assert res["radius_m"] == 200.0

    # Defensibility check: no unsubstantiated non-existence claims
    if not res["available"]:
        assert "does not" in res["audit_note"].lower()


def test_street_level_distance_math():
    """Validates haversine distance calculation between GPS coordinates."""
    # Same point distance must be 0
    d_zero = haversine_distance_m(27.5, 71.9, 27.5, 71.9)
    assert d_zero == 0.0

    # 1 degree latitude is approximately 111,195 meters
    d_lat = haversine_distance_m(27.0, 71.0, 28.0, 71.0)
    assert 110000 <= d_lat <= 112000


def test_build_validation_hud_card_error_bars():
    """Ensures Validation HUD outputs explicit error margins on all physical dimensions."""
    tender = {
        "id": 1,
        "tender_number": "NHAI-BR-2021-01",
        "title": "Bridge over Chambal",
        "work_start": "2021-01-01",
        "work_end": "2023-12-31"
    }
    scores = {
        "verdict": "CONSISTENT",
        "overall_score": 0.88,
        "spatial_score": 0.95,
        "temporal_score": 0.90,
        "object_score": 0.85,
        "size_score": 0.80,
        "persistence_score": 0.85
    }
    poly_metrics = {
        "nominal_gsd_m_per_px": 0.6,
        "physical_dimensions": {
            "length_estimate": "385 +/- 8 m",
            "width_estimate": "12.4 +/- 1.2 m"
        }
    }
    shadow_metrics = {
        "height_estimate": "14.8 +/- 3.1 m",
        "solar_elevation_deg": 48.2
    }

    hud = build_validation_hud_card(
        tender=tender,
        scores=scores,
        polygon_metrics=poly_metrics,
        shadow_metrics=shadow_metrics
    )

    assert hud["verdict"] == "CONSISTENT"
    assert len(hud["physical_dimensions"]) >= 2

    # Every dimension MUST contain explicit error bounds (+/-)
    for dim in hud["physical_dimensions"]:
        assert "+/-" in dim["value_with_error"]


def test_validation_hud_never_claims_fraud():
    """Guarantees defensible audit language: strictly zero mentions of 'fraud' or 'ghost'."""
    tender = {
        "id": 2,
        "tender_number": "NHAI-FAIL-02",
        "title": "Overdue Culvert Project",
        "work_start": "2019-01-01",
        "work_end": "2021-01-01"
    }
    scores = {
        "verdict": "POTENTIAL MISMATCH",
        "overall_score": 0.22,
        "spatial_score": 0.10,
        "temporal_score": 0.15,
        "object_score": 0.20,
        "size_score": 0.25,
        "persistence_score": 0.30,
        "status_justification": "Past scheduled completion with no detected structure"
    }

    hud = build_validation_hud_card(tender=tender, scores=scores)

    hud_str = str(hud).lower()
    assert "fraud" not in hud_str
    assert "ghost" not in hud_str
    assert "scam" not in hud_str

    # Must retain legal disclaimer
    assert "legal_disclaimer" in hud
    assert "probabilistic" in hud["legal_disclaimer"].lower()


def test_api_street_level_endpoint():
    """Tests the GET /api/tenders/{tender_id}/street-level API route."""
    tenders_res = client.get("/api/tenders")
    assert tenders_res.status_code == 200
    tenders = tenders_res.json()
    assert len(tenders) > 0
    t_id = tenders[0]["id"]

    res = client.get(f"/api/tenders/{t_id}/street-level")
    assert res.status_code == 200
    data = res.json()
    assert "provider" in data
    assert "ground_truth_status" in data
    assert "audit_note" in data


def test_api_validation_hud_endpoint():
    """Tests the GET /api/tenders/{tender_id}/validation-hud API route."""
    tenders_res = client.get("/api/tenders")
    assert tenders_res.status_code == 200
    tenders = tenders_res.json()
    assert len(tenders) > 0
    t_id = tenders[0]["id"]

    res = client.get(f"/api/tenders/{t_id}/validation-hud")
    assert res.status_code == 200
    data = res.json()
    assert data["tender_id"] == t_id
    assert "verdict" in data
    assert "physical_dimensions" in data
    assert "contractual_status" in data
    assert "legal_disclaimer" in data
