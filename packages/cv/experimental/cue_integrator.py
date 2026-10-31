"""
packages/cv/experimental/cue_integrator.py
==========================================
Auxiliary Cue Integrator for Experimental Pretrained Models.

CRITICAL ARCHITECTURAL CONSTRAINTS:
1. Each experimental model output enters the evidence vector as a NEW auxiliary cue
   with its own error bar and failure flags.
2. An experimental cue MUST NEVER override the rule score or alter the verdict by itself.
3. If an experimental model fails or is disabled, the core pipeline continues seamlessly.
"""

from typing import Dict, Any, Optional, List
import numpy as np

from packages.cv.experimental.sam_segmenter import SAMSegmenter, ENABLE_EXP_SAM
from packages.cv.experimental.open_vocab_detector import OpenVocabDetector, ENABLE_EXP_OWL_VIT
from packages.cv.experimental.foundation_embedder import FoundationEmbedder, ENABLE_EXP_EMBEDDINGS


def evaluate_experimental_cues(
    patch_before: Optional[np.ndarray],
    patch_after: Optional[np.ndarray],
    project_type: str = "bridge",
    effective_m_per_px: float = 0.6
) -> Dict[str, Any]:
    """
    Evaluates enabled experimental models and returns auxiliary cue structures.
    Does NOT modify rule scores or final verdicts.
    """
    cues = {}

    # 1. SAM Refined Polygon Metrics
    if ENABLE_EXP_SAM and patch_after is not None:
        try:
            sam = SAMSegmenter()
            detections = sam.detect(patch_after, labels=[project_type], gsd_m_per_px=effective_m_per_px)
            if detections:
                top = detections[0]
                m = top.get("metrics", {})
                cues["cue_exp_sam"] = {
                    "available": True,
                    "model": top.get("model", "sam"),
                    "length_m": m.get("physical_length_m", 0.0),
                    "width_m": m.get("physical_width_m", 0.0),
                    "aspect_ratio": m.get("aspect_ratio", 0.0),
                    "solidity": m.get("solidity", 0.0),
                    "error_bar_m": round(effective_m_per_px * 1.5, 2),
                    "status": "SAM_POLYGON_EXTRACTED"
                }
            else:
                cues["cue_exp_sam"] = {
                    "available": False,
                    "status": "SAM_NO_POLYGON",
                    "error_bar_m": 0.0
                }
        except Exception as e:
            cues["cue_exp_sam"] = {"available": False, "status": "SAM_FAILED", "error": str(e)}
    else:
        cues["cue_exp_sam"] = {"available": False, "status": "SAM_DISABLED"}

    # 2. Open-Vocabulary Zero-Shot Detector (OWL-ViT)
    if ENABLE_EXP_OWL_VIT and patch_after is not None:
        try:
            detector = OpenVocabDetector()
            targets = [project_type, "bridge", "solar panels", "building", "dam", "highway"]
            dets = detector.detect(patch_after, labels=targets)
            if dets:
                best = max(dets, key=lambda d: d.get("score", 0.0))
                cues["cue_exp_detector"] = {
                    "available": True,
                    "model": best.get("model", "owl_vit"),
                    "detected_label": best.get("label"),
                    "score": round(float(best.get("score", 0.0)), 3),
                    "error_bar": 0.12,
                    "box": best.get("box_or_mask"),
                    "status": "OWL_VIT_OBJECT_DETECTED"
                }
            else:
                cues["cue_exp_detector"] = {
                    "available": False,
                    "status": "OWL_VIT_NO_DETECTION",
                    "score": 0.0,
                    "error_bar": 0.0
                }
        except Exception as e:
            cues["cue_exp_detector"] = {"available": False, "status": "OWL_VIT_FAILED", "error": str(e)}
    else:
        cues["cue_exp_detector"] = {"available": False, "status": "OWL_VIT_DISABLED"}

    # 3. Foundation Model Latent Similarity (Prithvi / Clay)
    if ENABLE_EXP_EMBEDDINGS and patch_before is not None and patch_after is not None:
        try:
            embedder = FoundationEmbedder()
            sim_res = embedder.compute_similarity(patch_before, patch_after)
            cues["cue_exp_foundation_embeddings"] = {
                "available": sim_res.get("available", False),
                "similarity_score": sim_res.get("similarity_score", 0.5),
                "structural_change_score": sim_res.get("structural_change_score", 0.5),
                "error_bar": sim_res.get("error_bar", 0.15),
                "status": "EMBEDDINGS_COMPUTED"
            }
        except Exception as e:
            cues["cue_exp_foundation_embeddings"] = {
                "available": False,
                "status": "EMBEDDINGS_FAILED",
                "error": str(e)
            }
    else:
        cues["cue_exp_foundation_embeddings"] = {
            "available": False,
            "status": "EMBEDDINGS_DISABLED"
        }

    return cues

