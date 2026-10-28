import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
import datetime
import math
import numpy as np

from packages.cv.shadow_height import (
    calculate_solar_position,
    calculate_height_from_shadow,
    estimate_shadow_from_patch,
    evaluate_height_consistency,
)
from packages.cv.multi_cue_verifier import evaluate_candidate_cues
from packages.schemas.claims_spec import ClaimsSpec
from packages.cv.scoring import generate_evidence_chain


def test_solar_position_delhi_noon():
    """Solar position for Delhi (28.61N, 77.21E) on April 15 around local noon."""
    dt = datetime.datetime(2024, 4, 15, 6, 45, tzinfo=datetime.timezone.utc)
    res = calculate_solar_position(28.61, 77.21, dt)

    assert "solar_elevation_deg" in res
    assert "solar_azimuth_deg" in res
    assert "shadow_direction_deg" in res

    # High sun at midday in April in Delhi (> 65 degrees)
    assert 65.0 <= res["solar_elevation_deg"] <= 85.0
    # Sun should be in the southern sky (azimuth roughly 140 - 220 deg)
    assert 140.0 <= res["solar_azimuth_deg"] <= 220.0
    # Shadow points opposite to sun
    expected_shadow_dir = (res["solar_azimuth_deg"] + 180.0) % 360.0
    assert abs(res["shadow_direction_deg"] - expected_shadow_dir) < 0.1


def test_calculate_height_from_shadow_with_error_propagation():
    """
    Validates h = L * tan(alpha) and error propagation:
    For L = 5.0m +/- 1.0m at alpha = 71.3 deg +/- 1.0 deg:
    h is approx 14.8m +/- 3.1m, formatted as '14.8 +/- 3.1 m'.
    """
    res = calculate_height_from_shadow(
        shadow_length_m=5.0,
        solar_elevation_deg=71.3,
        shadow_length_err_m=1.0,
        solar_elevation_err_deg=1.0,
    )
    assert res["is_valid"] is True
    assert 13.0 <= res["height_m"] <= 16.5
    assert 2.0 <= res["height_err_m"] <= 4.5
    assert "+/-" in res["height_formatted"]
    assert "m" in res["height_formatted"]


def test_shadow_height_rejection_of_unsuitable_angles():
    """Grazing angles <= 5 deg or near 90 deg cannot reliably invert height."""
    # Grazing sun (e.g. 3 degrees)
    res_grazing = calculate_height_from_shadow(10.0, 3.0)
    assert res_grazing["is_valid"] is False
    assert "unsuitable" in res_grazing["reason"].lower()

    # Sun overhead (89 degrees)
    res_overhead = calculate_height_from_shadow(1.0, 89.0)
    assert res_overhead["is_valid"] is False


def test_synthetic_patch_shadow_detection():
    """Tests shadow detection on synthetic image with bright object and dark cast shadow."""
    patch = np.full((100, 100, 3), 180, dtype=np.uint8)  # Background
    # Bright structure in center
    patch[40:60, 40:60] = 240
    # Dark shadow cast to the North (top, y: 25 to 40, x: 40 to 60)
    # If solar azimuth is South (180 deg), shadow points North (0 deg / 360 deg)
    patch[25:40, 40:60] = 30

    det = estimate_shadow_from_patch(
        image_np=patch,
        bbox_xyxy=(40, 40, 60, 60),
        solar_azimuth_deg=180.0,  # Sun in South -> shadow in North
        effective_m_per_px=2.0,
    )
    assert det["detected"] is True
    assert det["shadow_px"] >= 10
    assert det["shadow_length_m"] >= 20.0
    assert det["shadow_length_err_m"] > 0


def test_multi_cue_characteristics_chart_and_ambiguity_gating():
    """
    Tests evaluation of 5 candidate cues and verified characteristics chart output.
    A high-scoring candidate is confident (is_ambiguous=False), skipping Gemini.
    """
    claims = ClaimsSpec(project_type="bridge", length_m=450.0, lanes=6)
    polygon = {
        "physical_length_m": 435.0,
        "physical_length_err_m": 12.0,
        "physical_width_m": 24.0,
        "aspect_ratio": 4.5,
        "solidity": 0.88,
        "length_formatted": "435 +/- 12 m",
    }
    topo = {
        "topological_score": 0.88,
        "status": "CONSISTENT",
        "declared_obstacles": ["waterway (Ganga)"],
        "evidence_summary": "Bridge spans documented waterway",
    }
    shadow = {
        "height_m": 15.0,
        "height_err_m": 2.5,
        "height_formatted": "15.0 +/- 2.5 m",
    }
    temporal = {
        "has_change": True,
        "change_fraction": 0.08,
        "candidate_regions_count": 1,
    }

    eval_res = evaluate_candidate_cues(
        project_type="bridge",
        claims_spec=claims,
        polygon_metrics=polygon,
        topology_evidence=topo,
        temporal_results=temporal,
        shadow_data=shadow,
    )

    chart = eval_res["characteristics_chart"]
    assert len(chart) == 5  # 5 cues

    cue_names = [c["cue_name"] for c in chart]
    assert "Ground Scale & Length" in cue_names
    assert "Shadow & Height Inversion" in cue_names
    assert "Footprint Morphometry" in cue_names
    assert "Topological Crossing" in cue_names
    assert "Multi-temporal Persistence" in cue_names

    # All cues should be CONSISTENT
    for row in chart:
        assert row["status"] == "CONSISTENT"
        assert "fraud" not in row["notes"].lower()

    assert eval_res["composite_rule_score"] >= 0.75
    assert eval_res["rule_verdict"] == "CONSISTENT"
    # Rule engine is confident -> Gemini call skipped!
    assert eval_res["is_ambiguous"] is False
    assert eval_res["gemini_decision"] == "USE_RULE_ENGINE_EVIDENCE"


def test_characteristics_chart_in_evidence_chain():
    """Characteristics chart must be formatted into Section 17 audit evidence chain."""
    claim = {"tender_number": "T-BR-99", "project_type": "bridge"}
    obs = {"after_scene_id": "S2_OPTICAL"}
    score = {"verdict": "CONSISTENT", "overall_score": 0.88}
    chart = [
        {"cue_name": "Scale", "measured_value": "420 +/- 8 m", "status": "CONSISTENT"},
        {"cue_name": "Shadow Height", "measured_value": "14 +/- 3 m", "status": "CONSISTENT"},
    ]
    struct_verif = {
        "structure_detected": True,
        "confidence_score": 0.88,
        "characteristics_chart": chart,
    }

    evidence = generate_evidence_chain(claim, obs, score, structure_verification=struct_verif)
    chart_ev = next((e for e in evidence if "Characteristics Chart" in e["title"]), None)

    assert chart_ev is not None
    assert chart_ev["type"] == "OBSERVATION"
    assert "420 +/- 8 m" in chart_ev["description"]
    assert "14 +/- 3 m" in chart_ev["description"]
    assert len(chart_ev["metadata"]["characteristics_chart"]) == 2
