"""
packages/cv/experimental/base.py
================================
Common interfaces for pluggable experimental models.

Contracts:
- Detector.detect(image_patch, labels: list[str]) -> list[{label, box_or_mask, score}]
- Embedder.embed(image_patch) -> vector
- Lazy imports: Never load heavy frameworks on initial package import.
- Purely local: Zero API keys, zero network calls during inference.
- Non-blocking: Output enters as an auxiliary cue, NEVER overrides rule scores.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Union
import numpy as np


class Detector(ABC):
    """Abstract interface for local object detection and segmentation."""
    @abstractmethod
    def detect(
        self,
        image_patch: np.ndarray,
        labels: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Executes detection on an image patch for target semantic labels.
        Returns list of dicts:
          [{"label": str, "box_or_mask": Union[list, np.ndarray], "score": float, ...}]
        """
        pass


class Embedder(ABC):
    """Abstract interface for spatial foundation embeddings."""
    @abstractmethod
    def embed(self, image_patch: np.ndarray) -> np.ndarray:
        """
        Computes dense embedding vector for an image patch.
        Returns 1D numpy array representing patch semantics.
        """
        pass

