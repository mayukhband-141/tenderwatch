import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from packages.cv.scoring import calculate_verification_scores, generate_evidence_chain

def test_insufficient_imagery_verdict():
    scores = calculate_verification_scores(
        project_type="bridge",
        change_detection_results={"change_fraction": 0.0, "candidate_regions_count": 0, "candidate_regions": []},
        has_before_imagery=False,
        has_during_imagery=False,
        has_after_imagery=False
    )
    assert scores["verdict"] == "INSUFFICIENT IMAGERY"
    assert scores["overall_score"] == 0.0

def test_strong_evidence_gives_consistent():
    scores = calculate_verification_scores(
        project_type="bridge",
        change_detection_results={
            "change_fraction": 0.08,
            "candidate_regions_count": 2,
            "candidate_regions": [{"is_linear": True, "pixel_area": 1200}]
        },
        has_before_imagery=True,
        has_during_imagery=True,
        has_after_imagery=True,
        spatial_distance_offset_meters=0.0
    )
    assert scores["overall_score"] >= 0.78
    assert scores["verdict"] in ("CONSISTENT", "LIKELY CONSISTENT")

def test_verdict_is_never_fraud():
    """System must never output the word 'fraud' under any circumstance — Section 30 Risk 7."""
    for p_type in ["bridge", "highway", "solar_farm", "building", "dam"]:
        scores = calculate_verification_scores(
            project_type=p_type,
            change_detection_results={"change_fraction": 0.0, "candidate_regions_count": 0, "candidate_regions": []},
            has_before_imagery=True,
            has_during_imagery=False,
            has_after_imagery=False
        )
        assert "fraud" not in scores["verdict"].lower()

def test_evidence_chain_separation():
    """Claim, Observation, and Inference must be strictly separated (Section 17)."""
    claim = {
        "tender_number": "T-100",
        "project_type": "bridge",
        "work_start": "2020-01-01",
        "work_end": "2022-01-01",
        "estimated_value": 50000000.0
    }
    obs = {
        "scenes_count": 3,
        "candidate_regions_count": 1,
        "change_fraction": 0.04
    }
    score = {
        "verdict": "CONSISTENT",
        "overall_score": 0.85,
        "spatial_score": 0.90,
        "temporal_score": 0.88
    }
    evidence = generate_evidence_chain(claim, obs, score)
    assert len(evidence) >= 3
    types = [e["type"] for e in evidence]
    assert "CLAIM" in types
    assert "OBSERVATION" in types
    assert "INFERENCE" in types
    for item in evidence:
        assert "fraud" not in item["title"].lower()
        assert "fraud" not in item["description"].lower()
