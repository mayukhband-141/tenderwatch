import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import pytest
from packages.schemas.claims_spec import ClaimsSpec, CrossesSpec
from packages.crawler.ollama_extractor import _fallback_regex_extraction
from packages.geo.topological_gate import score_candidate_pin_topology

def test_claims_spec_structure_and_defaults():
    spec = ClaimsSpec(
        type="bridge",
        subtype="rob",
        crosses=CrossesSpec(kind="rail", name="Delhi-Howrah Line"),
        length_m=850.0,
        lanes=2
    )
    d = spec.to_dict()
    assert d["type"] == "bridge"
    assert d["subtype"] == "rob"
    assert d["crosses"]["kind"] == "rail"
    assert d["crosses"]["name"] == "Delhi-Howrah Line"
    assert d["length_m"] == 850.0
    assert d["lanes"] == 2


def test_regex_extraction_extracts_claims_spec():
    sample_text = (
        "National Highways Authority of India\n"
        "Tender Notice No: NHAI/2023/ROB/104\n"
        "Construction of 4-lane Road Over Bridge (ROB) over Delhi-Ambala Railway Line at Sonipat.\n"
        "Estimated Cost: Rs. 145.50 Crore. Length: 1250 m. Lanes: 4.\n"
        "Start: 2021-03-01 Due: 2024-06-30."
    )
    extracted = _fallback_regex_extraction(sample_text)
    assert extracted["project_type"] == "bridge"
    spec = extracted.get("claims_spec")
    assert spec is not None
    assert spec["subtype"] == "rob"
    assert spec["crosses"]["kind"] == "rail"
    assert spec["length_m"] == 1250.0
    assert spec["lanes"] == 4
    assert spec["cost"]["estimated_value"] == 1455000000.0


def test_regex_extraction_river_bridge():
    sample_text = (
        "Notice Inviting Tender No: PWD/BR/2022/99\n"
        "Construction of 6-lane High Level Major Bridge across River Ganga at Patna.\n"
        "Approx. Value: ₹ 450 Cr. Length: 4200 meters. 6-lane.\n"
        "Commencement: 2020-05-10 Completion: 2025-12-31."
    )
    extracted = _fallback_regex_extraction(sample_text)
    spec = extracted.get("claims_spec")
    assert spec is not None
    assert spec["subtype"] == "bridge"
    assert spec["crosses"]["kind"] == "river"
    assert "ganga" in spec["crosses"]["name"].lower()
    assert spec["length_m"] == 4200.0
    assert spec["lanes"] == 6


def test_topological_gate_river_crossing():
    claims = {
        "type": "bridge",
        "subtype": "bridge",
        "crosses": {"kind": "river", "name": "Ganga"}
    }
    mock_elements = [
        {
            "tags": {"waterway": "river", "name": "River Ganga"},
            "geometry": [
                {"lat": 25.6008, "lon": 85.1500},
                {"lat": 25.6010, "lon": 85.1510}
            ]
        }
    ]
    # Pin at 25.6000, 85.1500 (approx 88 m south of 25.6008)
    res = score_candidate_pin_topology(25.6000, 85.1500, claims, mock_elements=mock_elements)
    assert res["matches_claim"] is True
    assert res["score"] >= 0.90
    assert any("matches claimed water crossing" in ev for ev in res["evidence"])
    assert any("River Ganga" in ev or "Ganga" in ev for ev in res["evidence"])


def test_topological_gate_rob_railway_crossing():
    claims = {
        "type": "bridge",
        "subtype": "rob",
        "crosses": {"kind": "rail", "name": "Indian Railways"}
    }
    mock_elements = [
        {
            "tags": {"railway": "rail", "name": "Delhi-Kanpur Main Line"},
            "geometry": [
                {"lat": 28.5005, "lon": 77.2500},
                {"lat": 28.5015, "lon": 77.2505}
            ]
        }
    ]
    # Pin at 28.5000, 77.2500 (~55m away)
    res = score_candidate_pin_topology(28.5000, 77.2500, claims, mock_elements=mock_elements)
    assert res["matches_claim"] is True
    assert res["score"] >= 0.90
    assert any("matches claimed ROB/RUB rail crossing" in ev for ev in res["evidence"])


def test_topological_gate_soft_failure_when_no_feature_found():
    claims = {
        "type": "bridge",
        "subtype": "bridge",
        "crosses": {"kind": "river", "name": "Ganga"}
    }
    # Empty elements list (e.g., dry plain or unmapped stream)
    res = score_candidate_pin_topology(25.6000, 85.1500, claims, mock_elements=[])
    # Must NOT raise exception and must NOT hard fail with score 0
    assert res["matches_claim"] is False
    assert 0.40 <= res["score"] <= 0.50
    assert any("No mapped waterway detected" in ev for ev in res["evidence"])
