import numpy as np
from typing import Dict, Any, List, Tuple
from PIL import Image, ImageDraw

try:
    import cv2
    HAS_OPENCV = True
except ImportError:
    HAS_OPENCV = False

def detect_image_changes(
    image_t0: np.ndarray,
    image_t1: np.ndarray,
    threshold: int = 35,
    min_area_pixels: int = 50,
    apply_morphology: bool = True
) -> Dict[str, Any]:
    """
    Classical change detection implementation as specified in Section 13:
    1. Image difference calculation abs(image_t1 - image_t0)
    2. Intensity thresholding
    3. Morphological filtering (opening/closing)
    4. Connected components analysis
    5. Candidate change regions extraction
    """
    # Convert to grayscale if 3-channel
    if len(image_t0.shape) == 3:
        gray_t0 = np.dot(image_t0[..., :3], [0.2989, 0.5870, 0.1140]).astype(np.float32)
    else:
        gray_t0 = image_t0.astype(np.float32)

    if len(image_t1.shape) == 3:
        gray_t1 = np.dot(image_t1[..., :3], [0.2989, 0.5870, 0.1140]).astype(np.float32)
    else:
        gray_t1 = image_t1.astype(np.float32)

    # Difference calculation
    diff = np.abs(gray_t1 - gray_t0)

    # Thresholding
    binary_mask = (diff > threshold).astype(np.uint8)

    # Morphological filtering (remove isolated noise pixels, smooth boundaries)
    if apply_morphology and HAS_OPENCV and binary_mask.size > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_OPEN, kernel)

    candidate_regions = []
    total_change_pixels = 0

    if HAS_OPENCV:
        num_labels, labeled_map, stats, centroids = cv2.connectedComponentsWithStats(
            binary_mask, connectivity=8
        )
        for feat_id in range(1, num_labels):
            area = int(stats[feat_id, cv2.CC_STAT_AREA])
            if area < min_area_pixels:
                continue

            total_change_pixels += area
            min_x = int(stats[feat_id, cv2.CC_STAT_LEFT])
            min_y = int(stats[feat_id, cv2.CC_STAT_TOP])
            width = int(stats[feat_id, cv2.CC_STAT_WIDTH])
            height = int(stats[feat_id, cv2.CC_STAT_HEIGHT])
            max_x = min_x + width - 1
            max_y = min_y + height - 1

            cx, cy = centroids[feat_id]
            aspect_ratio = float(max(width, height)) / float(max(1, min(width, height)))

            candidate_regions.append({
                "region_id": int(feat_id),
                "bbox_pixels": [int(min_x), int(min_y), int(max_x), int(max_y)],
                "center_pixels": [int(round(cx)), int(round(cy))],
                "pixel_area": int(area),
                "aspect_ratio": round(aspect_ratio, 2),
                "is_linear": aspect_ratio >= 3.0
            })
    else:
        labeled_map, num_features = simple_connected_components(binary_mask)
        for feat_id in range(1, num_features + 1):
            points = np.argwhere(labeled_map == feat_id)
            area = len(points)
            if area < min_area_pixels:
                continue

            total_change_pixels += area
            min_y, min_x = points.min(axis=0)
            max_y, max_x = points.max(axis=0)

            width = int(max_x - min_x + 1)
            height = int(max_y - min_y + 1)
            aspect_ratio = float(max(width, height)) / float(max(1, min(width, height)))

            candidate_regions.append({
                "region_id": feat_id,
                "bbox_pixels": [int(min_x), int(min_y), int(max_x), int(max_y)],
                "center_pixels": [int((min_x + max_x) // 2), int((min_y + max_y) // 2)],
                "pixel_area": int(area),
                "aspect_ratio": round(aspect_ratio, 2),
                "is_linear": aspect_ratio >= 3.0
            })

    candidate_regions.sort(key=lambda r: r["pixel_area"], reverse=True)

    return {
        "candidate_regions_count": len(candidate_regions),
        "total_change_pixels": total_change_pixels,
        "change_fraction": round(float(total_change_pixels) / float(image_t0.shape[0] * image_t0.shape[1]), 4),
        "candidate_regions": candidate_regions[:10]
    }

def simple_connected_components(binary: np.ndarray) -> Tuple[np.ndarray, int]:
    """
    Lightweight fallback 8-connectivity connected components labeling.
    """
    h, w = binary.shape
    labeled = np.zeros((h, w), dtype=np.int32)
    current_label = 0

    for y in range(h):
        for x in range(w):
            if binary[y, x] == 1 and labeled[y, x] == 0:
                current_label += 1
                queue = [(y, x)]
                labeled[y, x] = current_label

                while queue:
                    cy, cx = queue.pop(0)
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            ny, nx = cy + dy, cx + dx
                            if 0 <= ny < h and 0 <= nx < w:
                                if binary[ny, nx] == 1 and labeled[ny, nx] == 0:
                                    labeled[ny, nx] = current_label
                                    queue.append((ny, nx))

    return labeled, current_label

def generate_synthetic_phase_imagery(
    project_type: str,
    width: int = 256,
    height: int = 256
) -> Dict[str, Image.Image]:
    """
    Generates realistic before, during, and after simulated satellite scenes
    for testing the end-to-end verification and visual evidence presentation.
    """
    # Base terrain: green/brown agricultural landscape
    np.random.seed(42)
    base_color = (68, 102, 54) # Earthy green
    
    # 1. Before Image: Natural landscape
    img_before = Image.new("RGB", (width, height), color=base_color)
    draw_before = ImageDraw.Draw(img_before)
    # Add river or topography
    draw_before.line([(0, height // 2), (width, height // 2 + 20)], fill=(40, 75, 110), width=18)
    
    # 2. During Image: Earthworks and foundation
    img_during = img_before.copy()
    draw_during = ImageDraw.Draw(img_during)
    # Construction earthworks in yellow-brown
    draw_during.rectangle([width // 3, height // 3, 2 * width // 3, 2 * height // 3], fill=(160, 140, 95))
    
    # 3. After Image: Completed infrastructure
    img_after = img_during.copy()
    draw_after = ImageDraw.Draw(img_after)
    
    if project_type.lower() in ("bridge", "highway", "railway"):
        # Linear structure across the river/terrain
        draw_after.line([(width // 4, height // 4), (3 * width // 4, 3 * height // 4)], fill=(210, 215, 220), width=10)
    elif project_type.lower() == "solar_farm":
        # Regular dark blue solar panel grid
        for rx in range(width // 4, 3 * width // 4, 15):
            for ry in range(height // 4, 3 * height // 4, 15):
                draw_after.rectangle([rx, ry, rx + 10, ry + 10], fill=(25, 45, 95))
    else: # Building or industrial
        draw_after.rectangle([width // 3 + 10, height // 3 + 10, 2 * width // 3 - 10, 2 * height // 3 - 10], fill=(225, 225, 230))
        
    return {
        "before": img_before,
        "during": img_during,
        "after": img_after
    }
