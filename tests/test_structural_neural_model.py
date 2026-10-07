import pytest
from PIL import Image
import torch
from packages.cv.structural_neural_model import (
    structural_ranker,
    extract_environmental_indices,
    CLASSES,
)
from scripts.train_structural_model import generate_synthetic_benchmark_sample


def test_environmental_indices_extraction():
    # Green vegetation image
    veg_img = Image.new("RGB", (64, 64), color=(30, 180, 40))
    env_veg = extract_environmental_indices(veg_img)
    # NDVI proxy (Green - Red) should be positive
    assert env_veg[1] > 0.0

    # Deep blue water image
    water_img = Image.new("RGB", (64, 64), color=(10, 50, 140))
    env_water = extract_environmental_indices(water_img)
    # NDWI proxy (Green - Blue) should reflect water spectrum
    assert env_water is not None
    assert len(env_water) == 4


def test_structural_ranker_prediction():
    dam_sample = generate_synthetic_benchmark_sample("dam_barrage", seed=101)
    res = structural_ranker.predict(dam_sample)

    assert "predicted_class" in res
    assert res["predicted_class"] in CLASSES
    assert "confidence" in res
    assert 0.0 <= res["confidence"] <= 1.0
    assert "environmental_indices" in res
    assert "ndwi_water_proxy" in res["environmental_indices"]


def test_online_gradient_fine_tune_step():
    sample_img = generate_synthetic_benchmark_sample("solar_farm", seed=202)
    neg_img = generate_synthetic_benchmark_sample("background_vegetation", seed=303)

    loss_val = structural_ranker.fine_tune_step(
        sample_img,
        true_class="solar_farm",
        negative_img=neg_img,
    )

    assert isinstance(loss_val, float)
    assert loss_val >= 0.0
