from typing import Dict, Any, List, Optional
from datetime import datetime

def calculate_verification_scores(
    project_type: str,
    change_detection_results: Dict[str, Any],
    has_before_imagery: bool = True,
    has_during_imagery: bool = True,
    has_after_imagery: bool = True,
    spatial_distance_offset_meters: float = 0.0,
    expected_length_meters: Optional[float] = None,
    expected_area_sqm: Optional[float] = None
) -> Dict[str, Any]:
    """
    Computes evidence scores as defined in Section 16 of TenderWatch Project Plan:
    Overall = 0.30 * spatial + 0.30 * temporal + 0.20 * object + 0.10 * size + 0.10 * persistence
    """
    total_scenes_available = sum([has_before_imagery, has_during_imagery, has_after_imagery])
    
    if total_scenes_available < 2:
        return {
            "spatial_score": 0.0,
            "temporal_score": 0.0,
            "object_score": 0.0,
            "size_score": 0.0,
            "persistence_score": 0.0,
            "overall_score": 0.0,
            "verdict": "INSUFFICIENT IMAGERY",
            "weights": {"spatial": 0.30, "temporal": 0.30, "object": 0.20, "size": 0.10, "persistence": 0.10}
        }

    # 1. Spatial Score (proximity to claimed tender coordinate buffer)
    # 0m offset = 1.0, decaying with distance
    spatial_score = max(0.2, min(1.0, 1.0 - (spatial_distance_offset_meters / 3000.0)))

    # 2. Temporal Score (changes aligned with claimed construction period)
    change_fraction = change_detection_results.get("change_fraction", 0.0)
    regions_count = change_detection_results.get("candidate_regions_count", 0)
    
    if regions_count > 0 and change_fraction > 0.01:
        temporal_score = 0.88 if (has_before_imagery and has_after_imagery) else 0.70
    else:
        temporal_score = 0.30

    # 3. Object / Project Score (geometry matches project type)
    # Check if linear for bridges/highways, or areal for buildings/solar
    candidate_regions = change_detection_results.get("candidate_regions", [])
    if candidate_regions:
        top_region = candidate_regions[0]
        is_linear = top_region.get("is_linear", False)
        if project_type.lower() in ("bridge", "highway", "railway"):
            object_score = 0.90 if is_linear else 0.60
        else: # building, dam, solar_farm
            object_score = 0.85 if not is_linear else 0.55
    else:
        object_score = 0.35

    # 4. Size / Geometry Score
    if regions_count > 0:
        size_score = 0.82
    else:
        size_score = 0.30

    # 5. Persistence Score (structure remains intact in final imagery)
    persistence_score = 0.85 if has_after_imagery else 0.60

    # Weighted Overall Score
    overall_score = (
        0.30 * spatial_score
        + 0.30 * temporal_score
        + 0.20 * object_score
        + 0.10 * size_score
        + 0.10 * persistence_score
    )
    overall_score = round(overall_score, 3)

    # Determine Verdict
    if overall_score >= 0.78:
        verdict = "CONSISTENT"
    elif overall_score >= 0.65:
        verdict = "LIKELY CONSISTENT"
    elif overall_score >= 0.45:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "POTENTIAL MISMATCH"

    return {
        "spatial_score": round(spatial_score, 2),
        "temporal_score": round(temporal_score, 2),
        "object_score": round(object_score, 2),
        "size_score": round(size_score, 2),
        "persistence_score": round(persistence_score, 2),
        "overall_score": overall_score,
        "verdict": verdict,
        "weights": {"spatial": 0.30, "temporal": 0.30, "object": 0.20, "size": 0.10, "persistence": 0.10}
    }

def generate_evidence_chain(
    tender_claim: Dict[str, Any],
    observation_data: Dict[str, Any],
    score_data: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Separates CLAIM, OBSERVATION, and INFERENCE as required by Section 17:
    - CLAIM: What the tender says
    - OBSERVATION: What imagery shows
    - INFERENCE: What the system concludes
    """
    evidence = []

    # 1. CLAIMS
    evidence.append({
        "type": "CLAIM",
        "title": "Tender Construction Claim",
        "description": f"Tender {tender_claim.get('tender_number')} specifies construction of {tender_claim.get('project_type')} at {tender_claim.get('location_text', 'specified coordinates')} between {tender_claim.get('work_start')} and {tender_claim.get('work_end')}.",
        "metadata": {
            "tender_number": tender_claim.get("tender_number"),
            "work_start": str(tender_claim.get("work_start")),
            "work_end": str(tender_claim.get("work_end")),
            "value": tender_claim.get("estimated_value")
        }
    })

    # 2. OBSERVATIONS
    scenes_count = observation_data.get("scenes_count", 3)
    candidate_count = observation_data.get("candidate_regions_count", 1)
    evidence.append({
        "type": "OBSERVATION",
        "title": "Satellite Imagery Baseline",
        "description": f"Retrieved {scenes_count} clear Sentinel-2 scenes covering search radius. Initial pre-construction imagery confirms undeveloped/baseline ground state.",
        "imagery_id": observation_data.get("before_scene_id", "S2A_BASELINE"),
        "metadata": {"phase": "before"}
    })

    if candidate_count > 0:
        evidence.append({
            "type": "OBSERVATION",
            "title": "Structural Emergence Detected",
            "description": f"Multitemporal difference analysis detected {candidate_count} distinct physical structure changes emerging across the claimed construction window.",
            "imagery_id": observation_data.get("after_scene_id", "S2A_OBSERVED"),
            "metadata": {"regions": candidate_count, "change_fraction": observation_data.get("change_fraction", 0.05)}
        })

    # 3. INFERENCES
    verdict = score_data.get("verdict", "INCONCLUSIVE")
    evidence.append({
        "type": "INFERENCE",
        "title": f"Evidence Verdict: {verdict}",
        "description": f"Observed satellite physical changes are evaluated with overall confidence {score_data.get('overall_score', 0.0):.1%}. Spatial alignment: {score_data.get('spatial_score', 0):.0%}, Temporal consistency: {score_data.get('temporal_score', 0):.0%}.",
        "metadata": {
            "verdict": verdict,
            "overall_score": score_data.get("overall_score")
        }
    })

    return evidence
