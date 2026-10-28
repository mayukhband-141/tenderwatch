from typing import Dict, Any, List, Optional
from datetime import datetime

def calculate_verification_scores(
    project_type: str,
    change_detection_results: Optional[Dict[str, Any]] = None,
    structure_verification: Optional[Dict[str, Any]] = None,
    has_before_imagery: bool = True,
    has_during_imagery: bool = True,
    has_after_imagery: bool = True,
    spatial_distance_offset_meters: float = 0.0,
    expected_length_meters: Optional[float] = None,
    expected_area_sqm: Optional[float] = None,
    work_start: Optional[Any] = None,
    work_end: Optional[Any] = None,
    revised_completion_date: Optional[Any] = None,
    eot_count: int = 0,
    cancellation_status: str = "active",
    current_date: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Computes evidence scores as defined in Section 16 of TenderWatch Project Plan:
    Overall = 0.30 * spatial + 0.30 * temporal + 0.20 * object + 0.10 * size + 0.10 * persistence

    If Gemini Vision `structure_verification` is provided, scores are grounded directly
    in multimodal satellite intelligence.
    """
    total_scenes_available = sum([has_before_imagery, has_during_imagery, has_after_imagery])
    
    if total_scenes_available < 1:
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
    # 0m offset = 1.0, decaying with distance from target
    spatial_score = max(0.15, min(1.0, 1.0 - (spatial_distance_offset_meters / 3000.0)))

    # --- Mode A: Grounded Multimodal Vision (Gemini) ---
    if structure_verification is not None:
        detected = structure_verification.get("structure_detected", False)
        gemini_conf = float(structure_verification.get("confidence_score", 0.5))
        status = structure_verification.get("completion_status", "none").lower()
        features = structure_verification.get("structural_features", [])

        # 2. Object / Structural Match Score
        if detected:
            object_score = min(0.98, max(0.70, gemini_conf))
        elif status == "under_construction":
            object_score = 0.65
        else:
            # Structure not detected (e.g. empty river or field)
            object_score = max(0.10, round(0.35 - (gemini_conf * 0.25), 2))

        # 3. Temporal Score
        if detected and status == "completed":
            temporal_score = 0.95 if has_after_imagery else 0.80
        elif detected and status == "under_construction":
            temporal_score = 0.75
        elif not detected:
            temporal_score = 0.20
        else:
            temporal_score = 0.40

        # 4. Size & Feature Match Score
        if detected:
            # Scaled by number of distinct civil features recognized
            feature_bonus = min(0.20, len(features) * 0.05)
            size_score = min(0.96, 0.75 + feature_bonus)
        else:
            size_score = 0.15

        # 5. Persistence Score
        if detected and status == "completed":
            persistence_score = 0.96
        elif detected and status == "under_construction":
            persistence_score = 0.72
        else:
            persistence_score = 0.15

    # --- Mode B: Classical CV Difference Fallback ---
    else:
        change_res = change_detection_results or {}
        change_fraction = change_res.get("change_fraction", 0.0)
        regions_count = change_res.get("candidate_regions_count", 0)
        
        if regions_count > 0 and change_fraction > 0.01:
            temporal_score = 0.88 if (has_before_imagery and has_after_imagery) else 0.70
        else:
            temporal_score = 0.30

        candidate_regions = change_res.get("candidate_regions", [])
        if candidate_regions:
            top_region = candidate_regions[0]
            is_linear = top_region.get("is_linear", False)
            if project_type.lower() in ("bridge", "highway", "railway"):
                object_score = 0.90 if is_linear else 0.60
            else:
                object_score = 0.85 if not is_linear else 0.55
        else:
            object_score = 0.35

        size_score = 0.82 if regions_count > 0 else 0.30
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
    is_detected = structure_verification.get("structure_detected", False) if structure_verification else (overall_score >= 0.75)
    
    if is_detected and overall_score >= 0.78:
        verdict = "CONSISTENT"
    elif is_detected and overall_score >= 0.60:
        verdict = "LIKELY CONSISTENT"
    elif overall_score >= 0.40:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "POTENTIAL MISMATCH"

    # Contractual Status Check Gate ("Never flag a project before scheduled completion")
    from packages.audit.status_gate import evaluate_contractual_status, enforce_status_check_gate
    status_info = evaluate_contractual_status(
        work_start=work_start,
        work_end=work_end,
        revised_end=revised_completion_date,
        eot_count=eot_count,
        cancellation_status=cancellation_status,
        current_date=current_date
    )
    status_completion_str = structure_verification.get("completion_status", "unknown") if structure_verification else "unknown"
    verdict, status_justification = enforce_status_check_gate(
        preliminary_verdict=verdict,
        status_info=status_info,
        structure_detected=is_detected,
        completion_status=status_completion_str
    )

    return {
        "spatial_score": round(spatial_score, 2),
        "temporal_score": round(temporal_score, 2),
        "object_score": round(object_score, 2),
        "size_score": round(size_score, 2),
        "persistence_score": round(persistence_score, 2),
        "overall_score": overall_score,
        "verdict": verdict,
        "contractual_status": status_info,
        "status_justification": status_justification,
        "weights": {"spatial": 0.30, "temporal": 0.30, "object": 0.20, "size": 0.10, "persistence": 0.10}
    }

def generate_evidence_chain(
    tender_claim: Dict[str, Any],
    observation_data: Dict[str, Any],
    score_data: Dict[str, Any],
    structure_verification: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """
    Separates CLAIM, OBSERVATION, and INFERENCE as required by Section 17:
    - CLAIM: What the tender document states
    - OBSERVATION: What satellite imagery & AI vision actually reveals
    - INFERENCE: System's formal audit evaluation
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

    # Contractual Timeline Claim
    if score_data.get("contractual_status"):
        c_status = score_data["contractual_status"]
        evidence.append({
            "type": "CLAIM",
            "title": "Contractual Timeline & Status",
            "description": f"{c_status.get('status_statement', '')} Effective target: {c_status.get('effective_completion_date', 'N/A')}.",
            "metadata": {
                "status_code": c_status.get("status_code"),
                "effective_completion_date": c_status.get("effective_completion_date"),
                "eot_count": c_status.get("eot_count", 0),
                "is_active": c_status.get("is_contractually_active", False)
            }
        })

    # 2. OBSERVATIONS
    if structure_verification:
        detected = structure_verification.get("structure_detected", False)
        visual_desc = structure_verification.get("visual_evidence", "Satellite imagery inspected.")
        features = structure_verification.get("structural_features", [])
        status = structure_verification.get("completion_status", "unknown").upper()
        provider = structure_verification.get("provider", "Gemini Vision Intelligence")

        obs_title = f"Multimodal AI Analysis: {status}" if detected else "Multimodal AI Analysis: NO STRUCTURE FOUND"
        feat_str = f" Distinct features identified: {', '.join(features)}." if features else ""
        
        evidence.append({
            "type": "OBSERVATION",
            "title": obs_title,
            "description": f"{visual_desc}{feat_str} (Inspected by {provider})",
            "imagery_id": observation_data.get("after_scene_id", "S2_OPTICAL_HIGHRES"),
            "metadata": {
                "detected": detected,
                "status": status,
                "confidence": structure_verification.get("confidence_score"),
                "features": features
            }
        })

        if structure_verification.get("contextual_subtype"):
            subtype = structure_verification.get("contextual_subtype")
            ctx_reason = structure_verification.get("contextual_match_reasoning", "")
            evidence.append({
                "type": "OBSERVATION",
                "title": f"Structural Discrimination: {subtype.upper()}",
                "description": f"Contextual matcher resolved visual candidate matching tender claim: {ctx_reason}",
                "imagery_id": observation_data.get("after_scene_id", "S2_OPTICAL_HIGHRES"),
                "metadata": {
                    "subtype": subtype,
                    "reasoning": ctx_reason,
                    "contextual_match": True
                }
            })
    else:
        scenes_count = observation_data.get("scenes_count", 3)
        candidate_count = observation_data.get("candidate_regions_count", 0)
        evidence.append({
            "type": "OBSERVATION",
            "title": "Satellite Imagery Baseline",
            "description": f"Retrieved clear satellite scenes covering search radius. Candidate regions detected: {candidate_count}.",
            "imagery_id": observation_data.get("before_scene_id", "S2A_BASELINE"),
            "metadata": {"scenes": scenes_count}
        })

    # Add Characteristics Chart Observation if available
    chart = None
    if structure_verification and structure_verification.get("characteristics_chart"):
        chart = structure_verification.get("characteristics_chart")
    elif observation_data.get("characteristics_chart"):
        chart = observation_data.get("characteristics_chart")

    if chart:
        cue_summaries = []
        for cue in chart:
            cue_summaries.append(f"{cue.get('cue_name', 'Cue')}: {cue.get('measured_value', 'N/A')} [{cue.get('status', 'N/A')}]")
        chart_desc = "Multi-cue physical audit: " + "; ".join(cue_summaries)
        evidence.append({
            "type": "OBSERVATION",
            "title": "Characteristics Chart: Multi-Cue Physical Evidence",
            "description": chart_desc,
            "imagery_id": observation_data.get("after_scene_id", "S2_OPTICAL_HIGHRES"),
            "metadata": {
                "characteristics_chart": chart,
                "cue_count": len(chart),
            }
        })

    # 3. INFERENCES
    verdict = score_data.get("verdict", "INCONCLUSIVE")
    overall = score_data.get("overall_score", 0.0)
    audit_concl = structure_verification.get("audit_conclusion") if structure_verification else ""
    summary_msg = f" {audit_concl}" if audit_concl else ""

    evidence.append({
        "type": "INFERENCE",
        "title": f"Evidence Verdict: {verdict}",
        "description": f"Satellite evidence yields overall confidence of {overall:.1%}. Spatial alignment: {score_data.get('spatial_score', 0):.0%}, Structural match: {score_data.get('object_score', 0):.0%}, Temporal consistency: {score_data.get('temporal_score', 0):.0%}.{summary_msg}",
        "metadata": {
            "verdict": verdict,
            "overall_score": overall
        }
    })

    return evidence
