import numpy as np
from typing import Dict, Any, List, Tuple, Optional
from PIL import Image, ImageDraw

try:
    import cv2
    HAS_OPENCV = True
except ImportError:
    HAS_OPENCV = False

from packages.geo.ground_resolution import (
    calculate_ground_resolution,
    format_measurement_with_error,
    cross_check_scale_with_lanes,
    compare_measured_against_claim
)

def detect_image_changes(
    image_t0: np.ndarray,
    image_t1: np.ndarray,
    threshold: int = 35,
    min_area_pixels: int = 50,
    apply_morphology: bool = True,
    lat: float = 20.0,
    zoom: int = 16,
    sensor: str = "esri",
    claims_spec: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Classical change detection implementation with ground-resolution scaling:
    1. Image difference calculation abs(image_t1 - image_t0)
    2. Intensity thresholding
    3. Morphological filtering (opening/closing)
    4. Connected components analysis
    5. OpenCV contour metrics: findContours, contourArea, perimeter, minAreaRect, solidity
    6. Ground-resolution scaling: m/px from tile math with error margins ('420 +/- 8 m')
    7. Claims spec comparison with delta and tolerance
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

    # Calculate real ground resolution
    res_info = calculate_ground_resolution(lat=lat, zoom=zoom, sensor=sensor)
    m_per_px = res_info["effective_m_per_px"]
    m_per_px_err = res_info["error_m_per_px"]

    claimed_length_m = None
    claimed_area_sqm = None
    claimed_lanes = None
    if claims_spec:
        claimed_length_m = claims_spec.get("length_m")
        claimed_area_sqm = claims_spec.get("area_sqm")
        claimed_lanes = claims_spec.get("lanes")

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

            # Precise OpenCV contour extraction
            comp_mask = (labeled_map == feat_id).astype(np.uint8)
            contours, _ = cv2.findContours(comp_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            contour_area = float(area)
            perimeter = 0.0
            solidity = 1.0
            oriented_aspect_ratio = aspect_ratio
            length_px = float(max(width, height))
            width_px = float(min(width, height))
            rect_angle = 0.0

            if contours:
                main_cnt = max(contours, key=cv2.contourArea)
                c_area = cv2.contourArea(main_cnt)
                if c_area > 0:
                    contour_area = c_area
                perimeter = float(cv2.arcLength(main_cnt, True))
                hull = cv2.convexHull(main_cnt)
                hull_area = cv2.contourArea(hull)
                if hull_area > 0:
                    solidity = round(float(contour_area) / float(hull_area), 3)

                # Oriented minimum bounding rectangle
                rect = cv2.minAreaRect(main_cnt)
                (rect_cx, rect_cy), (rw, rh), rect_angle = rect
                length_px = float(max(rw, rh))
                width_px = float(min(rw, rh))
                if width_px > 0:
                    oriented_aspect_ratio = round(length_px / width_px, 2)

            # Ground-resolution physical scaling
            length_m = length_px * m_per_px
            length_err_m = max(2.0, (length_m * 0.04) + (m_per_px_err * length_px))
            width_m = width_px * m_per_px
            width_err_m = max(1.0, (width_m * 0.04) + (m_per_px_err * width_px))
            area_sqm = contour_area * (m_per_px ** 2)
            area_sqm_err = area_sqm * 0.08
            area_ha = area_sqm / 10000.0
            area_ha_err = area_sqm_err / 10000.0

            # Scale sanity check against lane counts
            lane_check = cross_check_scale_with_lanes(width_m, claimed_lanes) if claimed_lanes else None

            # Compare to claims spec
            spec_comp = None
            if claimed_length_m:
                spec_comp = compare_measured_against_claim(
                    length_m, length_err_m, claimed_length_m, tolerance_pct=0.20, unit="m"
                )

            candidate_regions.append({
                "region_id": int(feat_id),
                "bbox_pixels": [int(min_x), int(min_y), int(max_x), int(max_y)],
                "center_pixels": [int(round(cx)), int(round(cy))],
                "pixel_area": int(area),
                "aspect_ratio": round(aspect_ratio, 2),
                "is_linear": aspect_ratio >= 3.0,
                # New OpenCV polygon contour & physical metrics
                "contour_area_px": round(contour_area, 1),
                "perimeter_px": round(perimeter, 1),
                "solidity": solidity,
                "oriented_aspect_ratio": oriented_aspect_ratio,
                "min_area_rect": {
                    "length_px": round(length_px, 1),
                    "width_px": round(width_px, 1),
                    "angle_deg": round(rect_angle, 1)
                },
                "metrics_physical": {
                    "length": format_measurement_with_error(length_m, length_err_m, "m"),
                    "width": format_measurement_with_error(width_m, width_err_m, "m"),
                    "area_sqm": format_measurement_with_error(area_sqm, area_sqm_err, "m²", decimals=0),
                    "area_hectares": format_measurement_with_error(area_ha, area_ha_err, "ha", decimals=2),
                    "length_m": round(length_m, 1),
                    "length_err_m": round(length_err_m, 1),
                    "width_m": round(width_m, 1),
                    "area_sqm_val": round(area_sqm, 1),
                    "area_ha_val": round(area_ha, 3)
                },
                "lane_sanity_check": lane_check,
                "claims_comparison": spec_comp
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
            length_px = float(max(width, height))
            width_px = float(min(width, height))

            length_m = length_px * m_per_px
            length_err_m = max(2.0, (length_m * 0.05))
            width_m = width_px * m_per_px
            width_err_m = max(1.0, (width_m * 0.05))
            area_sqm = float(area) * (m_per_px ** 2)
            area_sqm_err = area_sqm * 0.10
            area_ha = area_sqm / 10000.0

            spec_comp = None
            if claimed_length_m:
                spec_comp = compare_measured_against_claim(
                    length_m, length_err_m, claimed_length_m, tolerance_pct=0.20, unit="m"
                )

            candidate_regions.append({
                "region_id": feat_id,
                "bbox_pixels": [int(min_x), int(min_y), int(max_x), int(max_y)],
                "center_pixels": [int((min_x + max_x) // 2), int((min_y + max_y) // 2)],
                "pixel_area": int(area),
                "aspect_ratio": round(aspect_ratio, 2),
                "is_linear": aspect_ratio >= 3.0,
                "contour_area_px": float(area),
                "perimeter_px": float((width + height) * 2),
                "solidity": 0.85,
                "oriented_aspect_ratio": round(aspect_ratio, 2),
                "min_area_rect": {
                    "length_px": round(length_px, 1),
                    "width_px": round(width_px, 1),
                    "angle_deg": 0.0
                },
                "metrics_physical": {
                    "length": format_measurement_with_error(length_m, length_err_m, "m"),
                    "width": format_measurement_with_error(width_m, width_err_m, "m"),
                    "area_sqm": format_measurement_with_error(area_sqm, area_sqm_err, "m²", decimals=0),
                    "area_hectares": format_measurement_with_error(area_ha, area_ha * 0.1, "ha", decimals=2),
                    "length_m": round(length_m, 1),
                    "length_err_m": round(length_err_m, 1),
                    "width_m": round(width_m, 1),
                    "area_sqm_val": round(area_sqm, 1),
                    "area_ha_val": round(area_ha, 3)
                },
                "lane_sanity_check": cross_check_scale_with_lanes(width_m, claimed_lanes) if claimed_lanes else None,
                "claims_comparison": spec_comp
            })

    candidate_regions.sort(key=lambda r: r["pixel_area"], reverse=True)

    primary_meas = candidate_regions[0]["metrics_physical"] if candidate_regions else None
    primary_comp = candidate_regions[0]["claims_comparison"] if candidate_regions else None

    return {
        "candidate_regions_count": len(candidate_regions),
        "total_change_pixels": total_change_pixels,
        "change_fraction": round(float(total_change_pixels) / float(image_t0.shape[0] * image_t0.shape[1]), 4),
        "candidate_regions": candidate_regions[:10],
        "ground_resolution": res_info,
        "primary_measurement": primary_meas,
        "primary_comparison": primary_comp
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
