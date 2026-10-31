"""
packages/cv/experimental/__init__.py
====================================
Pluggable experimental models: SAM, Open-Vocabulary Detectors, and Foundation Embeddings.
Lazy-imported and strictly isolated from the default production pipeline.
"""

from packages.cv.experimental.base import Detector, Embedder
from packages.cv.experimental.sam_segmenter import SAMSegmenter, ENABLE_EXP_SAM
from packages.cv.experimental.open_vocab_detector import OpenVocabDetector, ENABLE_EXP_OWL_VIT
from packages.cv.experimental.foundation_embedder import FoundationEmbedder, ENABLE_EXP_EMBEDDINGS
from packages.cv.experimental.cue_integrator import evaluate_experimental_cues

__all__ = [
    "Detector",
    "Embedder",
    "SAMSegmenter",
    "OpenVocabDetector",
    "FoundationEmbedder",
    "evaluate_experimental_cues",
    "ENABLE_EXP_SAM",
    "ENABLE_EXP_OWL_VIT",
    "ENABLE_EXP_EMBEDDINGS",
]

