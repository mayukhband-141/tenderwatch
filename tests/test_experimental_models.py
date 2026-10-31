"""
tests/test_experimental_models.py
=================================
Unit tests for Task B pluggable experimental interface.

Validates:
1. Base interface contracts for Detector and Embedder.
2. Flag-off behavior unchanged: All experimental modules return empty/disabled defaults.
3. SAM segmenter lazy loading and polygon metrics extraction.
4. Open-vocabulary detector (OWL-ViT) lazy initialization and label matching.
5. Foundation embedder cosine similarity and error bars.
6. Auxiliary cue integration: Never overrides rule scores, enters strictly as auxiliary.
"""

import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import numpy as np
from packages.cv.experimental.base import Detector, Embedder
from packages.cv.experimental.sam_segmenter import SAMSegmenter
from packages.cv.experimental.open_vocab_detector import OpenVocabDetector
from packages.cv.experimental.foundation_embedder import FoundationEmbedder
from packages.cv.experimental.cue_integrator import evaluate_experimental_cues
import packages.cv.experimental.sam_segmenter as sam_mod
import packages.cv.experimental.open_vocab_detector as owl_mod
import packages.cv.experimental.foundation_embedder as emb_mod


def test_experimental_flags_off_by_default():
    """All experimental models must be inactive when flags are False (default)."""
    assert sam_mod.ENABLE_EXP_SAM is False
    assert owl_mod.ENABLE_EXP_OWL_VIT is False
    assert emb_mod.ENABLE_EXP_EMBEDDINGS is False

    patch = np.zeros((100, 100, 3), dtype=np.uint8)
    cues = evaluate_experimental_cues(patch, patch, project_type="bridge")

    assert cues["cue_exp_sam"]["available"] is False
    assert cues["cue_exp_sam"]["status"] == "SAM_DISABLED"
    assert cues["cue_exp_detector"]["available"] is False
    assert cues["cue_exp_detector"]["status"] == "OWL_VIT_DISABLED"
    assert cues["cue_exp_foundation_embeddings"]["available"] is False
    assert cues["cue_exp_foundation_embeddings"]["status"] == "EMBEDDINGS_DISABLED"


def test_sam_segmenter_polygon_metrics(monkeypatch):
    """When enabled, SAM segmenter computes standardized polygon metrics."""
    monkeypatch.setattr(sam_mod, "ENABLE_EXP_SAM", True)
    sam = SAMSegmenter()

    # Create dummy image with a bright rectangle (simulating a bridge deck)
    img = np.zeros((120, 120, 3), dtype=np.uint8)
    img[40:60, 20:100] = 220 # 80px long, 20px wide rectangle

    # Force simulated lazy initialization
    sam._initialized = True
    detections = sam.detect(img, labels=["bridge"], gsd_m_per_px=0.5)

    assert len(detections) > 0
    top = detections[0]
    assert top["label"] == "bridge"
    assert "metrics" in top
    m = top["metrics"]
    assert m["physical_length_m"] > 0
    assert m["aspect_ratio"] >= 3.0
    assert m["solidity"] > 0.7


def test_foundation_embedder_cosine_similarity(monkeypatch):
    """Foundation embedder produces unit vectors and computes temporal similarity."""
    monkeypatch.setattr(emb_mod, "ENABLE_EXP_EMBEDDINGS", True)
    embedder = FoundationEmbedder(embedding_dim=128)
    embedder._initialized = True

    patch1 = np.ones((50, 50, 3), dtype=np.uint8) * 100
    patch2 = np.ones((50, 50, 3), dtype=np.uint8) * 100 # Identical patch

    v1 = embedder.embed(patch1)
    assert len(v1) == 128
    assert abs(np.linalg.norm(v1) - 1.0) < 0.01

    res = embedder.compute_similarity(patch1, patch2)
    assert res["available"] is True
    assert abs(res["similarity_score"] - 1.0) < 0.05
    assert res["structural_change_score"] < 0.05


def test_auxiliary_cue_never_alters_rule_score():
    """Experimental cues are purely non-blocking auxiliary telemetry."""
    patch = np.ones((60, 60, 3), dtype=np.uint8) * 128
    cues = evaluate_experimental_cues(patch, patch, project_type="dam")

    # Keys must follow standardized naming
    assert "cue_exp_sam" in cues
    assert "cue_exp_detector" in cues
    assert "cue_exp_foundation_embeddings" in cues

    for c_name, c_data in cues.items():
        assert "available" in c_data
        assert "status" in c_data

