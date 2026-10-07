import pytest
from PIL import Image
from packages.cv.tender_contextual_matcher import (
    StructuralQuery,
    contextual_match_structure,
)
from packages.cv.scoring import generate_evidence_chain


def test_extract_structural_query():
    title = "Construction of Major Steel Arch Railway Bridge across Chenab River gorge at Kauri"
    desc = "Single span steel arch with height 359m over deep mountain canyon."
    q = StructuralQuery(tender_title=title, tender_text=desc, project_type="bridge")

    assert q.is_arch is True
    assert q.is_railway is True
    assert q.is_gorge is True
    assert q.river_name is not None
    assert "chenab" in q.river_name.lower()


def test_contextual_matcher_candidate_ranking():
    img = Image.new("RGB", (256, 256), color=(40, 50, 60))
    tender_title = "Steel Arch Railway Bridge across Chenab River Gorge"
    tender_text = "Northern Railway tender for steel arch bridge span across deep gorge."

    res = contextual_match_structure(
        image=img,
        project_type="bridge",
        tender_title=tender_title,
        tender_text=tender_text,
        lat=33.151,
        lon=74.881,
    )

    assert "winning_candidate" in res
    assert "match_confidence" in res
    assert res["winning_candidate"]["subtype"] in ("steel arch bridge", "arch bridge")
    assert res["winning_candidate"]["is_best_match"] is True


def test_evidence_chain_includes_discrimination_observation():
    tender_claim = {
        "tender_number": "NR-USBRL-BR-2018-04",
        "project_type": "bridge",
        "location_text": "Kauri, Reasi",
        "work_start": "2018-05-10",
        "work_end": "2022-12-31",
        "estimated_value": 14500000000,
    }
    obs_data = {"scenes_count": 3, "after_scene_id": "MAXAR_OPTICAL"}
    score_data = {
        "spatial_score": 0.95,
        "temporal_score": 0.90,
        "object_score": 0.92,
        "size_score": 0.88,
        "persistence_score": 0.90,
        "overall_score": 0.92,
        "verdict": "CONSISTENT",
    }
    struct_verif = {
        "structure_detected": True,
        "visual_evidence": "Found steel arch bridge crossing canyon.",
        "structural_features": ["curved steel lattice arch", "railway deck"],
        "completion_status": "completed",
        "confidence_score": 0.94,
        "contextual_subtype": "steel arch bridge",
        "contextual_match_reasoning": "Selected arch span over river gorge instead of road girder bridge.",
    }

    chain = generate_evidence_chain(
        tender_claim, obs_data, score_data, structure_verification=struct_verif
    )

    types = [item["type"] for item in chain]
    assert "CLAIM" in types
    assert "OBSERVATION" in types
    assert "INFERENCE" in types

    discrim_item = next(
        (
            item
            for item in chain
            if item.get("metadata", {}).get("contextual_match") is True
        ),
        None,
    )
    assert discrim_item is not None
    assert "STEEL ARCH BRIDGE" in discrim_item["title"]
    assert "Selected arch span" in discrim_item["description"]
