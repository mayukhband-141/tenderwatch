"""
Multi-Cue Evidence Verifier & Characteristics Chart Module.
Combines multiple physical, geometric, topological, and shadow cues into a
transparent, defensible candidate structure feature vector.

Generates a per-cue audit table (Characteristics Chart).
Evaluates a transparent rule-based score:
  - High confidence (S >= 0.70) -> CONSISTENT (Skips Gemini)
  - Clear mismatch (S < 0.35)   -> POTENTIAL_MISMATCH (Skips Gemini)
  - Ambiguous (0.35 <= S < 0.70) -> Invokes Gemini multimodal vision as tie-breaker
"""

import os
import logging
from typing import Dict, Any, List, Optional, Tuple
import datetime

from packages.schemas.claims_spec import ClaimsSpec
from packages.geo.ground_resolution import (
    calculate_ground_resolution,
    compare_measured_against_claim,
    format_measurement_with_error,
)
from packages.cv.shadow_height import (
    calculate_solar_position,
    calculate_height_from_shadow,
    estimate_shadow_from_patch,
    evaluate_height_consistency,
)

logger = logging.getLogger("tenderwatch.multi_cue")

FORCE_GEMINI_VERIFICATION = os.getenv("FORCE_GEMINI_VERIFICATION", "false").lower() == "true"


def evaluate_candidate_cues(
    project_type: str,
    claims_spec: Optional[ClaimsSpec] = None,
    polygon_metrics: Optional[Dict[str, Any]] = None,
    topology_evidence: Optional[Dict[str, Any]] = None,
    temporal_results: Optional[Dict[str, Any]] = None,
    shadow_data: Optional[Dict[str, Any]] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    acquisition_dt: Optional[datetime.datetime] = None,
    image_np: Optional[Any] = None,
    effective_m_per_px: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Evaluates 5 independent physical and contextual cues:
      1. Ground Scale & Dimensions (length, width, footprint vs claims)
      2. Shadow & Height (solar elevation, shadow inversion, typical bounds)
      3. Footprint Shape & Morphometry (aspect ratio, solidity, orientation)
      4. Topological Obstacle Crossing (waterway/railway/road alignment)
      5. Multi-temporal Change Persistence (before vs after intensity change)

    Returns a feature vector, per-cue Characteristics Chart, composite score,
    and ambiguity flag.
    """
    pt = (project_type or "bridge").lower()
    cues_table: List[Dict[str, Any]] = []
    cue_weights: Dict[str, float] = {}
    cue_scores: Dict[str, float] = {}

    # ---------------------------------------------------------
    # CUE 1: Ground Scale & Physical Dimensions
    # ---------------------------------------------------------
    scale_w = 0.25
    if polygon_metrics and polygon_metrics.get("physical_length_m"):
        meas_l = polygon_metrics.get("physical_length_m", 0.0)
        err_l = polygon_metrics.get("physical_length_err_m", 10.0)
        meas_w = polygon_metrics.get("physical_width_m", 0.0)
        meas_str = polygon_metrics.get("length_formatted", f"{meas_l:.0f} +/- {err_l:.0f} m")

        claimed_l = claims_spec.length_m if claims_spec else None
        if claimed_l:
            comp = compare_measured_against_claim(meas_l, claimed_l, err_l)
            if comp["within_tolerance"]:
                c1_score = 0.90
                c1_status = "CONSISTENT"
                c1_notes = f"Measured span {meas_str} matches claimed {claimed_l:.0f} m within tolerance ({comp['delta']})."
            else:
                diff = abs(comp.get("delta_raw", 0.0))
                c1_score = max(0.35, round(0.90 - (diff / max(1.0, claimed_l)) * 0.5, 2))
                c1_status = "POTENTIAL_MISMATCH" if diff > 50.0 else "CONSISTENT"
                c1_notes = f"Measured span {meas_str} diverges from claimed {claimed_l:.0f} m ({comp['delta']})."
            c1_exp = f"{claimed_l:.0f} m (Claimed)"
        else:
            # Baseline sanity check for project type
            if pt in ("bridge", "flyover") and meas_l >= 20.0:
                c1_score = 0.85
                c1_status = "CONSISTENT"
                c1_exp = ">= 20 m (Typical civil span)"
                c1_notes = f"Measured dimension {meas_str} represents plausible infrastructure span."
            elif pt == "building" and polygon_metrics.get("physical_area_sqm", 0) >= 100.0:
                c1_score = 0.85
                c1_status = "CONSISTENT"
                c1_exp = ">= 100 m² footprint"
                c1_notes = f"Measured footprint {polygon_metrics.get('area_formatted', 'N/A')} matches built structure."
            else:
                c1_score = 0.70
                c1_status = "CONSISTENT"
                c1_exp = "Within civil envelope"
                c1_notes = f"Dimension {meas_str} observed."
    else:
        c1_score = 0.50
        c1_status = "INCONCLUSIVE"
        meas_str = "No distinct contour isolated"
        c1_exp = f"Claimed: {claims_spec.length_m:.0f} m" if claims_spec and claims_spec.length_m else "N/A"
        c1_notes = "Physical scale unmeasured due to unresolved optical contour boundaries."

    cues_table.append({
        "cue_name": "Ground Scale & Length",
        "feature_name": "ground_scale",
        "weight": scale_w,
        "score": round(c1_score, 2),
        "status": c1_status,
        "measured_value": meas_str,
        "expected_value": c1_exp,
        "notes": c1_notes,
    })
    cue_scores["ground_scale"] = c1_score
    cue_weights["ground_scale"] = scale_w

    # ---------------------------------------------------------
    # CUE 2: Shadow Inversion & Structural Height
    # ---------------------------------------------------------
    height_w = 0.20
    sh_res = None
    if shadow_data and shadow_data.get("height_m"):
        h_val = shadow_data.get("height_m")
        h_err = shadow_data.get("height_err_m", 2.0)
        h_fmt = shadow_data.get("height_formatted", f"{h_val:.1f} +/- {h_err:.1f} m")
        eval_h = evaluate_height_consistency(pt, h_val, h_err)
        c2_score = eval_h["score"]
        c2_status = eval_h["status"]
        c2_meas = h_fmt
        c2_exp = f"{eval_h['typical_range'][0]}-{eval_h['typical_range'][1]} m (Typical envelope)"
        c2_notes = eval_h["notes"]
    elif lat is not None and lon is not None:
        # Compute solar position and check if shadow was detected or estimable
        sol_pos = calculate_solar_position(lat, lon, acquisition_dt)
        elev = sol_pos["solar_elevation_deg"]
        az = sol_pos["solar_azimuth_deg"]
        
        # If image patch and contour bbox provided, estimate shadow
        if image_np is not None and polygon_metrics and effective_m_per_px:
            bbox = polygon_metrics.get("bbox_xyxy", (10, 10, 50, 50))
            patch_shadow = estimate_shadow_from_patch(image_np, bbox, az, effective_m_per_px)
            if patch_shadow.get("detected"):
                sh_res = calculate_height_from_shadow(
                    patch_shadow["shadow_length_m"], elev, patch_shadow["shadow_length_err_m"]
                )
        
        if sh_res and sh_res.get("is_valid"):
            h_val = sh_res["height_m"]
            h_err = sh_res["height_err_m"]
            eval_h = evaluate_height_consistency(pt, h_val, h_err)
            c2_score = eval_h["score"]
            c2_status = eval_h["status"]
            c2_meas = sh_res["height_formatted"]
            c2_exp = f"{eval_h['typical_range'][0]}-{eval_h['typical_range'][1]} m"
            c2_notes = f"Sun elevation {elev:.1f}°, shadow cast inverted: {eval_h['notes']}"
        else:
            c2_score = 0.60
            c2_status = "INCONCLUSIVE"
            c2_meas = f"Solar elevation {elev:.1f}° (No shadow isolated)"
            c2_exp = "Detectable shadow cast"
            c2_notes = "Shadow gradient below radiometric contrast threshold for direct elevation inversion."
    else:
        c2_score = 0.50
        c2_status = "INCONCLUSIVE"
        c2_meas = "N/A"
        c2_exp = "N/A"
        c2_notes = "Acquisition coordinates/timestamp unavailable for solar geometry computation."

    cues_table.append({
        "cue_name": "Shadow & Height Inversion",
        "feature_name": "shadow_height",
        "weight": height_w,
        "score": round(c2_score, 2),
        "status": c2_status,
        "measured_value": c2_meas,
        "expected_value": c2_exp,
        "notes": c2_notes,
    })
    cue_scores["shadow_height"] = c2_score
    cue_weights["shadow_height"] = height_w

    # ---------------------------------------------------------
    # CUE 3: Footprint Shape & Morphometry
    # ---------------------------------------------------------
    shape_w = 0.20
    if polygon_metrics and polygon_metrics.get("aspect_ratio"):
        ar = polygon_metrics.get("aspect_ratio", 1.0)
        solidity = polygon_metrics.get("solidity", 0.8)

        if pt in ("bridge", "flyover", "highway", "railway"):
            # Linear structures expect elongated aspect ratio and reasonable solidity
            if ar >= 2.5 and solidity >= 0.50:
                c3_score = 0.90
                c3_status = "CONSISTENT"
                c3_notes = f"Elongated linear corridor (Aspect ratio: {ar:.2f}, Solidity: {solidity:.2f})."
            elif ar >= 1.5:
                c3_score = 0.75
                c3_status = "CONSISTENT"
                c3_notes = f"Moderately linear corridor (Aspect ratio: {ar:.2f})."
            else:
                c3_score = 0.45
                c3_status = "POTENTIAL_MISMATCH"
                c3_notes = f"Contour is squarish or compact (Aspect ratio: {ar:.2f}), diverging from expected linear corridor."
            c3_exp = "Elongated corridor (Aspect ratio >= 2.5)"
        else:
            # Polygonal structures (building, solar farm, dam)
            if 0.8 <= ar <= 4.0 and solidity >= 0.65:
                c3_score = 0.88
                c3_status = "CONSISTENT"
                c3_notes = f"Regular polygonal footprint (Solidity: {solidity:.2f}, Aspect ratio: {ar:.2f})."
            else:
                c3_score = 0.65
                c3_status = "CONSISTENT"
                c3_notes = f"Irregular perimeter (Solidity: {solidity:.2f})."
            c3_exp = "Compact polygonal polygon (Solidity >= 0.65)"

        c3_meas = f"Aspect: {ar:.2f}, Solidity: {solidity:.2f}"
    else:
        c3_score = 0.55
        c3_status = "INCONCLUSIVE"
        c3_meas = "N/A"
        c3_exp = "Aspect ratio >= 2.5" if pt in ("bridge", "highway") else "Polygonal"
        c3_notes = "Contour morphology uncomputed."

    cues_table.append({
        "cue_name": "Footprint Morphometry",
        "feature_name": "morphometry",
        "weight": shape_w,
        "score": round(c3_score, 2),
        "status": c3_status,
        "measured_value": c3_meas,
        "expected_value": c3_exp,
        "notes": c3_notes,
    })
    cue_scores["morphometry"] = c3_score
    cue_weights["morphometry"] = shape_w

    # ---------------------------------------------------------
    # CUE 4: Context / Topological Obstacle Crossing
    # ---------------------------------------------------------
    topo_w = 0.20
    if topology_evidence:
        c4_score = float(topology_evidence.get("topological_score", 0.5))
        c4_status = topology_evidence.get("status", "CONSISTENT")
        c4_meas = f"Topological alignment score: {c4_score:.2f}"
        declared = topology_evidence.get("declared_obstacles", [])
        c4_exp = f"Crosses: {', '.join(declared)}" if declared else "Physical alignment"
        c4_notes = topology_evidence.get("evidence_summary", "Topological alignment verified.")
    else:
        c4_score = 0.50
        c4_status = "INCONCLUSIVE"
        c4_meas = "Unscreened"
        c4_exp = "Water/rail/road alignment"
        c4_notes = "OSM topological screening not performed or skipped."

    cues_table.append({
        "cue_name": "Topological Crossing",
        "feature_name": "topological_crossing",
        "weight": topo_w,
        "score": round(c4_score, 2),
        "status": c4_status,
        "measured_value": c4_meas,
        "expected_value": c4_exp,
        "notes": c4_notes,
    })
    cue_scores["topological_crossing"] = c4_score
    cue_weights["topological_crossing"] = topo_w

    # ---------------------------------------------------------
    # CUE 5: Multi-temporal Persistence & Intensity Shift
    # ---------------------------------------------------------
    temp_w = 0.15
    if temporal_results:
        has_change = temporal_results.get("has_change", False)
        ch_frac = temporal_results.get("change_fraction", 0.0)
        cand_count = temporal_results.get("candidate_regions_count", 0)

        if has_change and ch_frac >= 0.01:
            c5_score = min(0.95, 0.70 + (ch_frac * 5.0))
            c5_status = "CONSISTENT"
            c5_notes = f"Significant structural emergence observed ({ch_frac:.1%} pixel area difference)."
        elif cand_count > 0:
            c5_score = 0.70
            c5_status = "CONSISTENT"
            c5_notes = f"{cand_count} candidate change regions isolated."
        else:
            c5_score = 0.30
            c5_status = "POTENTIAL_MISMATCH"
            c5_notes = "No statistically significant multi-temporal intensity change isolated."
        c5_meas = f"Change fraction: {ch_frac:.1%}"
        c5_exp = "Measurable multi-temporal construction delta"
    else:
        c5_score = 0.55
        c5_status = "INCONCLUSIVE"
        c5_meas = "N/A"
        c5_exp = "Delta >= 1%"
        c5_notes = "Multi-temporal baseline imagery comparisons not loaded."

    cues_table.append({
        "cue_name": "Multi-temporal Persistence",
        "feature_name": "temporal_persistence",
        "weight": temp_w,
        "score": round(c5_score, 2),
        "status": c5_status,
        "measured_value": c5_meas,
        "expected_value": c5_exp,
        "notes": c5_notes,
    })
    cue_scores["temporal_persistence"] = c5_score
    cue_weights["temporal_persistence"] = temp_w

    # ---------------------------------------------------------
    # Composite Rule-based Score Computation
    # ---------------------------------------------------------
    total_w = sum(cue_weights.values())
    composite_score = sum(cue_scores[k] * cue_weights[k] for k in cue_scores) / max(0.01, total_w)
    composite_score = round(composite_score, 3)

    # Ambiguity interval: [0.35, 0.70]
    # In this range, purely heuristic rule scoring is uncertain; Gemini is summoned.
    # Above 0.70 or below 0.35, the rule engine is confident.
    is_ambiguous = (0.35 <= composite_score <= 0.70)
    if FORCE_GEMINI_VERIFICATION:
        is_ambiguous = True

    if composite_score >= 0.70:
        rule_verdict = "CONSISTENT"
    elif composite_score < 0.35:
        rule_verdict = "POTENTIAL_MISMATCH"
    else:
        rule_verdict = "INCONCLUSIVE"

    return {
        "characteristics_chart": cues_table,
        "cue_scores": cue_scores,
        "composite_rule_score": composite_score,
        "rule_verdict": rule_verdict,
        "is_ambiguous": is_ambiguous,
        "gemini_decision": "INVOKE_GEMINI_TIEBREAKER" if is_ambiguous else "USE_RULE_ENGINE_EVIDENCE",
    }
