"""
packages/ml/shadow_model.py

Shadow Model Runner & Parallel ML Inference Pipeline
====================================================
Runs tabular LightGBM inference concurrently alongside the primary 7-phase
hardened rule engine.

Strict Constraints Enforced:
1. NON-DESTRUCTIVE: The primary rule engine and Gemini ambiguity fallback
   serve live traffic completely uninterrupted.
2. ZERO SILENT COUPLING: All ML exceptions, missing weights, or corrupt feature
   values fail silently and asynchronously relative to the main HTTP response.
3. COLD-START DATASET CURATION: When no model weights exist, feature payloads
   are safely logged to disk/DB for bootstrapping future models.
"""

import os
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional, Union
import numpy as np

from packages.ml.feature_bridge import (
    FEATURE_NAMES,
    vector_to_ordered_list,
)

logger = logging.getLogger("tenderwatch.shadow_ml")

DEFAULT_MODEL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models")
DEFAULT_MODEL_PATH = os.path.join(DEFAULT_MODEL_DIR, "shadow_lightgbm.txt")
COLD_START_LOG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "cold_start_features.jsonl"
)


class ShadowModelRunner:
    """
    Manages LightGBM model loading, cold-start fallback, and thread-safe inference.
    """

    def __init__(self, model_path: str = DEFAULT_MODEL_PATH):
        self.model_path = model_path
        self._booster = None
        self._is_loaded = False
        self._load_attempted = False

    def load_model(self) -> bool:
        """Attempts to load a trained LightGBM booster from disk."""
        if self._is_loaded:
            return True
        self._load_attempted = True

        if not os.path.exists(self.model_path):
            logger.info("Shadow ML: No trained model weights found at %s. Operating in cold-start logging mode.", self.model_path)
            return False

        try:
            import lightgbm as lgb
            self._booster = lgb.Booster(model_file=self.model_path)
            self._is_loaded = True
            logger.info("Shadow ML: Successfully loaded LightGBM model from %s", self.model_path)
            return True
        except Exception as e:
            logger.warning("Shadow ML: Failed to load LightGBM booster (%s). Falling back to cold-start mode.", e)
            self._booster = None
            self._is_loaded = False
            return False

    def predict(self, feature_vector: Dict[str, float]) -> Optional[float]:
        """
        Predicts structure consistency probability in [0.0, 1.0].
        Returns None if in cold-start mode or upon any error (Zero Silent Coupling).
        """
        try:
            if not self._is_loaded and not self._load_attempted:
                self.load_model()

            if not self._is_loaded or self._booster is None:
                # Log payload to cold-start training file for dataset curation
                self._log_cold_start_sample(feature_vector)
                return None

            ordered_features = vector_to_ordered_list(feature_vector)
            X = np.array([ordered_features], dtype=np.float32)

            # Raw prediction / probability from LightGBM
            preds = self._booster.predict(X)
            if preds is not None and len(preds) > 0:
                raw_prob = float(preds[0])
                # Ensure bounded in [0.0, 1.0]
                prob = max(0.0, min(1.0, raw_prob))
                return round(prob, 4)

            return None
        except Exception as e:
            logger.debug("Shadow ML: Silent prediction failure: %s", e)
            return None

    def _log_cold_start_sample(self, feature_vector: Dict[str, float]) -> None:
        """Safely writes candidate vector to cold-start log for model curation."""
        try:
            os.makedirs(os.path.dirname(COLD_START_LOG_PATH), exist_ok=True)
            record = {
                "timestamp": datetime.utcnow().isoformat(),
                "features": feature_vector,
            }
            with open(COLD_START_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except Exception as e:
            logger.debug("Shadow ML: Failed writing to cold-start file: %s", e)


_global_runner: Optional[ShadowModelRunner] = None


def get_shadow_runner(model_path: str = DEFAULT_MODEL_PATH) -> ShadowModelRunner:
    """Singleton getter for ShadowModelRunner."""
    global _global_runner
    if _global_runner is None or _global_runner.model_path != model_path:
        _global_runner = ShadowModelRunner(model_path=model_path)
    return _global_runner


def train_or_bootstrap_toy_model(model_path: str = DEFAULT_MODEL_PATH) -> bool:
    """
    Bootstraps a lightweight LightGBM model on synthetic physical rules
    for testing and instant readiness.
    """
    try:
        import lightgbm as lgb
        os.makedirs(os.path.dirname(model_path), exist_ok=True)

        # Create synthetic training set reflecting physical heuristics
        np.random.seed(42)
        n_samples = 120
        X = []
        y = []

        for _ in range(n_samples // 2):
            # Consistent samples (high aspect ratio, good shadow, topological crossing)
            vec = [
                float(np.random.uniform(50.0, 300.0)),  # length_m
                float(np.random.uniform(8.0, 24.0)),    # width_m
                float(np.random.uniform(2.5, 8.0)),     # aspect_ratio
                float(np.random.uniform(0.6, 0.95)),    # solidity
                float(np.random.uniform(8.0, 25.0)),    # shadow_height_m
                float(np.random.uniform(0.8, 1.0)),     # shadow_azimuth_alignment
                float(np.random.uniform(0.75, 1.0)),    # topological_score
                float(np.random.uniform(5.0, 30.0)),    # corridor_distance_m
                float(np.random.uniform(0.02, 0.15)),   # temporal_change_fraction
                float(np.random.uniform(0.7, 1.0)),     # temporal_persistence_score
                1.0,                                    # street_level_corroborated
                0.6,                                    # ground_resolution_m_per_px
            ]
            X.append(vec)
            y.append(1)

        for _ in range(n_samples // 2):
            # Mismatch samples (no change, low aspect ratio, no shadow)
            vec = [
                float(np.random.uniform(0.0, 15.0)),
                float(np.random.uniform(0.0, 10.0)),
                float(np.random.uniform(0.5, 1.4)),
                float(np.random.uniform(0.2, 0.5)),
                0.0,
                0.0,
                float(np.random.uniform(0.1, 0.4)),
                float(np.random.uniform(80.0, 500.0)),
                0.0,
                float(np.random.uniform(0.0, 0.3)),
                0.0,
                0.6,
            ]
            X.append(vec)
            y.append(0)

        train_data = lgb.Dataset(np.array(X), label=np.array(y), feature_name=FEATURE_NAMES)
        params = {
            "objective": "binary",
            "metric": "binary_logloss",
            "boosting_type": "gbdt",
            "learning_rate": 0.05,
            "num_leaves": 15,
            "verbose": -1,
            "min_data_in_leaf": 5,
        }
        booster = lgb.train(params, train_data, num_boost_round=25)
        booster.save_model(model_path)
        logger.info("Shadow ML: Bootstrapped toy model successfully saved to %s", model_path)
        return True
    except Exception as e:
        logger.warning("Shadow ML: Could not bootstrap toy model: %s", e)
        return False


def execute_shadow_inference_sync(
    tender_id: Union[int, str],
    feature_vector: Dict[str, float],
    rule_score: float,
    rule_verdict: str,
    gemini_called: bool = False,
    model_path: str = DEFAULT_MODEL_PATH,
    db_session=None,
) -> Dict[str, Any]:
    """
    Synchronous core for shadow inference and divergence logging.
    Guaranteed NEVER to raise exceptions to callers.
    """
    try:
        runner = get_shadow_runner(model_path=model_path)
        ml_prob = runner.predict(feature_vector)

        divergence_delta = None
        requires_review = 0
        if ml_prob is not None:
            divergence_delta = round(abs(float(rule_score) - ml_prob), 4)
            if divergence_delta >= 0.35:
                requires_review = 1

        # Database logging if session available
        if db_session is not None:
            try:
                from apps.api.models import AuditShadowLog
                # Normalize tender_id to int if possible
                t_id_int = int(tender_id) if str(tender_id).isdigit() else 1
                shadow_entry = AuditShadowLog(
                    tender_id=t_id_int,
                    feature_vector=feature_vector,
                    rule_score=float(rule_score),
                    rule_verdict=str(rule_verdict),
                    gemini_called=1 if gemini_called else 0,
                    ml_probability=ml_prob,
                    divergence_delta=divergence_delta,
                    requires_auditor_review=requires_review,
                    model_version="lightgbm-shadow-v0.1.0" if ml_prob is not None else "lightgbm-shadow-v0.1.0-cold",
                    timestamp=datetime.utcnow(),
                )
                db_session.add(shadow_entry)
                db_session.commit()
            except Exception as dbe:
                logger.debug("Shadow ML: Database audit log insert skipped: %s", dbe)

        return {
            "status": "success",
            "tender_id": tender_id,
            "rule_score": rule_score,
            "rule_verdict": rule_verdict,
            "ml_probability": ml_prob,
            "divergence_delta": divergence_delta,
            "requires_auditor_review": bool(requires_review),
            "is_cold_start": (ml_prob is None),
        }
    except Exception as e:
        logger.debug("Shadow ML: Execution failed silently: %s", e)
        return {
            "status": "failed_silent",
            "tender_id": tender_id,
            "rule_score": rule_score,
            "rule_verdict": rule_verdict,
            "ml_probability": None,
            "divergence_delta": None,
            "requires_auditor_review": False,
            "is_cold_start": True,
        }


async def run_shadow_inference(
    tender_id: Union[int, str],
    feature_vector: Dict[str, float],
    rule_score: float = 0.5,
    rule_verdict: str = "INCONCLUSIVE",
    gemini_called: bool = False,
    model_path: str = DEFAULT_MODEL_PATH,
) -> Dict[str, Any]:
    """
    Asynchronous runner for background tasks or concurrent coroutines.
    Guaranteed zero silent coupling to primary API threads.
    """
    try:
        from apps.api.database import SessionLocal
        db = SessionLocal()
        try:
            return execute_shadow_inference_sync(
                tender_id=tender_id,
                feature_vector=feature_vector,
                rule_score=rule_score,
                rule_verdict=rule_verdict,
                gemini_called=gemini_called,
                model_path=model_path,
                db_session=db,
            )
        finally:
            db.close()
    except Exception as e:
        logger.debug("Shadow ML: Async task wrapper failed silently: %s", e)
        return {
            "status": "failed_silent",
            "tender_id": tender_id,
            "rule_score": rule_score,
            "rule_verdict": rule_verdict,
            "ml_probability": None,
            "divergence_delta": None,
            "requires_auditor_review": False,
            "is_cold_start": True,
        }
