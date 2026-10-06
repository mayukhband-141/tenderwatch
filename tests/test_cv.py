import numpy as np
import pytest
from packages.cv.change_detection import detect_image_changes, generate_synthetic_phase_imagery

def test_identical_images_produce_zero_change():
    img = np.random.randint(0, 255, (128, 128, 3), dtype=np.uint8)
    result = detect_image_changes(img, img, threshold=30)
    assert result["candidate_regions_count"] == 0
    assert result["change_fraction"] < 0.001

def test_opposite_images_produce_maximum_change():
    img_before = np.zeros((128, 128, 3), dtype=np.uint8)
    img_after = np.full((128, 128, 3), 200, dtype=np.uint8)
    result = detect_image_changes(img_before, img_after, threshold=30)
    assert result["change_fraction"] > 0.90

def test_single_change_block_is_detected():
    img_before = np.zeros((128, 128, 3), dtype=np.uint8)
    img_after = img_before.copy()
    img_after[40:80, 40:80] = 200  # 40x40 block
    result = detect_image_changes(img_before, img_after, threshold=30)
    assert result["candidate_regions_count"] >= 1
    top_region = result["candidate_regions"][0]
    assert top_region["pixel_area"] >= 40 * 40 * 0.9  # allow edge margin

def test_linear_structure_flagged_as_linear():
    img_before = np.zeros((128, 128, 3), dtype=np.uint8)
    img_after = img_before.copy()
    img_after[60:65, 10:110] = 200  # 5x100 strip = very linear
    result = detect_image_changes(img_before, img_after, threshold=30, min_area_pixels=10)
    assert result["candidate_regions_count"] >= 1
    top = result["candidate_regions"][0]
    assert top["is_linear"] is True

def test_synthetic_phase_imagery_generation():
    phases = generate_synthetic_phase_imagery("bridge", width=64, height=64)
    assert "before" in phases
    assert "during" in phases
    assert "after" in phases
    assert phases["before"].size == (64, 64)
