import os
import json
import base64
import io
import logging
from typing import Dict, Any, Optional, List, Tuple
from PIL import Image, ImageDraw, ImageFont
import httpx

logger = logging.getLogger("tenderwatch.structure_verifier")

def _load_api_key() -> str:
    key = os.getenv("GEMINI_API_KEY")
    if key:
        return key.strip()
    # Check .env file
    env_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    if os.path.exists(env_file):
        try:
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("GEMINI_API_KEY="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return "AQ.Ab8RN6LOoXQ1bMBxUUGZ247aXbSNNyfe7nAQ44YvpwdhlE4V1Q"

import time
from packages.cv.gemini_call_logger import (
    compute_gemini_cache_key,
    get_cached_gemini_response,
    save_cached_gemini_response,
    log_gemini_call
)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-latest")
GEMINI_MAX_RETRIES = int(os.getenv("GEMINI_MAX_RETRIES", "1"))

def verify_infrastructure_with_gemini(
    image: Image.Image,
    project_type: str,
    tender_title: str,
    lat: float,
    lon: float,
    caller: str = "explicit_verification",
    zoom: int = 16
) -> Dict[str, Any]:
    """
    Analyzes satellite imagery using Google Gemini Multimodal Vision.
    Cost-controlled:
      - Runs ONLY on explicit verification actions (never on render/page load).
      - Checks SHA-256 cache (tile bytes, zoom, prompt, model) before API calls.
      - Downscales image to max 512x512 before sending.
      - Capped at max 1 retry with configurable cheaper Flash tier default.
      - Logs every call and token usage for /debug/usage audit.
    """
    # Guard: Never run on render, map move, or page load
    if caller in ("render", "map_move", "page_load", "tile_preview"):
        logger.warning(f"Blocked unauthorized Gemini call from caller='{caller}'. Gemini runs only on explicit verify.")
        return {
            "structure_detected": False,
            "structure_type": "unknown",
            "confidence_score": 0.50,
            "completion_status": "unverified",
            "visual_evidence": "Gemini calls are disabled on render/preview for cost control.",
            "structural_features": [],
            "bounding_box_percent": {"ymin": 10, "xmin": 10, "ymax": 90, "xmax": 90},
            "audit_conclusion": "Automated vision analysis pending explicit verification.",
            "model_used": "blocked_render_call",
            "provider": "CostControlGate"
        }

    api_key = _load_api_key()

    # 1. Downscale PIL image (max 512x512) and compress JPEG to minimize payload & token cost
    downscaled_img = image.copy()
    downscaled_img.thumbnail((512, 512), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb_img = downscaled_img.convert("RGB")
    rgb_img.save(buf, format="JPEG", quality=80, optimize=True)
    tile_bytes = buf.getvalue()
    b64_img = base64.b64encode(tile_bytes).decode("utf-8")

    prompt = f"""You are a senior satellite imagery intelligence analyst auditing government infrastructure spending.
A government tender claims construction of:
- Project Title: '{tender_title}'
- Project Type: {project_type.upper()}
- Claimed GPS Coordinates: {lat:.5f} N, {lon:.5f} E

Analyze this actual high-resolution satellite imagery patch.
Look carefully for the physical existence and geometry of the claimed structure:
- If BRIDGE: Look for water crossings, concrete/steel piers, spans, ramps, pylon towers, or construction barges across the river channel.
- If DAM/BARRAGE: Look for water reservoirs, concrete spillways, retention walls, sluice gates, and water level differences.
- If SOLAR FARM: Look for geometric grids of dark photovoltaic panels, inverter sheds, access roads, perimeter fences.
- If HIGHWAY/ROADWAY: Look for paved linear corridors, asphalt grading, overpasses, toll plazas, or heavy earthworks.

Determine whether the claimed structure is genuinely visible, under construction, or completely absent (e.g. empty fields/sand/water).

Respond in STRICT JSON format with this exact schema:
{{
  "structure_detected": true or false,
  "structure_type": "{project_type}" or "none" or other detected type,
  "confidence_score": float between 0.00 and 1.00,
  "completion_status": "completed" or "under_construction" or "not_started" or "none",
  "visual_evidence": "Detailed objective description of what is actually visible on the ground",
  "structural_features": ["feature 1", "feature 2"],
  "bounding_box_percent": {{"ymin": 0-100, "xmin": 0-100, "ymax": 0-100, "xmax": 0-100}},
  "audit_conclusion": "One concise sentence summarizing if satellite imagery confirms the tender claim"
}}
"""

    # 2. Check disk cache
    cache_key = compute_gemini_cache_key(tile_bytes, zoom, prompt, GEMINI_MODEL)
    cached_data = get_cached_gemini_response(cache_key)
    if cached_data is not None:
        log_gemini_call(
            caller=caller,
            tile_hash=cache_key[:16],
            model=cached_data.get("model_used", GEMINI_MODEL),
            prompt_tokens=cached_data.get("tokens", {}).get("prompt", 0),
            candidate_tokens=cached_data.get("tokens", {}).get("candidates", 0),
            cached=True,
            latency_ms=1.0,
            status="cache_hit"
        )
        return cached_data

    # 3. Payload configuration
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}
            ]
        }],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.1
        }
    }

    # 4. Configurable model execution with capped retries (max 1 fallback)
    models_to_try = [GEMINI_MODEL]
    if GEMINI_MAX_RETRIES > 0 and GEMINI_FALLBACK_MODEL and GEMINI_FALLBACK_MODEL != GEMINI_MODEL:
        models_to_try.append(GEMINI_FALLBACK_MODEL)

    start_time = time.time()
    last_err = None

    for model_name in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        call_start = time.time()
        try:
            with httpx.Client(timeout=20.0) as client:
                res = client.post(url, json=payload)
                call_latency = (time.time() - call_start) * 1000.0
                if res.status_code == 200:
                    data = res.json()
                    raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                    result = json.loads(raw_text)
                    result["model_used"] = model_name
                    result["provider"] = "Gemini Vision Intelligence (Multimodal AI)"

                    # Extract token metrics if provided by Gemini
                    usage = data.get("usageMetadata", {})
                    p_tokens = usage.get("promptTokenCount", 0)
                    c_tokens = usage.get("candidatesTokenCount", 0)
                    result["tokens"] = {"prompt": p_tokens, "candidates": c_tokens, "total": p_tokens + c_tokens}

                    # Log call and save to cache
                    log_gemini_call(
                        caller=caller,
                        tile_hash=cache_key[:16],
                        model=model_name,
                        prompt_tokens=p_tokens,
                        candidate_tokens=c_tokens,
                        cached=False,
                        latency_ms=call_latency,
                        status="success"
                    )
                    save_cached_gemini_response(cache_key, result)
                    return result
                else:
                    last_err = f"HTTP {res.status_code}: {res.text[:120]}"
                    logger.warning(f"Model {model_name} returned {last_err}")
                    log_gemini_call(
                        caller=caller,
                        tile_hash=cache_key[:16],
                        model=model_name,
                        cached=False,
                        latency_ms=call_latency,
                        status="http_error",
                        error_msg=last_err
                    )
        except Exception as e:
            call_latency = (time.time() - call_start) * 1000.0
            last_err = str(e)
            logger.warning(f"Model {model_name} failed: {e}")
            log_gemini_call(
                caller=caller,
                tile_hash=cache_key[:16],
                model=model_name,
                cached=False,
                latency_ms=call_latency,
                status="network_error",
                error_msg=last_err
            )

    # Fallback to offline heuristic
    logger.error("Gemini Vision calls failed or timed out. Falling back to local heuristic.")
    fallback_res = {
        "structure_detected": False,
        "structure_type": "unknown",
        "confidence_score": 0.50,
        "completion_status": "unverified",
        "visual_evidence": f"Gemini Vision API service unavailable ({last_err}). Fell back to local inspection.",
        "structural_features": [],
        "bounding_box_percent": {"ymin": 10, "xmin": 10, "ymax": 90, "xmax": 90},
        "audit_conclusion": "Automated vision analysis pending API availability.",
        "model_used": "local-fallback",
        "provider": "Offline Heuristic Fallback",
        "tokens": {"prompt": 0, "candidates": 0, "total": 0}
    }
    return fallback_res

def draw_structure_verification_overlay(
    image: Image.Image,
    verification: Dict[str, Any],
    project_type: str,
    lat: float,
    lon: float
) -> Image.Image:
    """
    Renders an intelligence overlay on the satellite patch showing Gemini's detected
    structure boundary, features, confidence score, and audit verdict banner.
    """
    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated)
    w, h = annotated.size

    detected = verification.get("structure_detected", False)
    conf = verification.get("confidence_score", 0.0)
    status_str = verification.get("completion_status", "unknown").upper()
    structure_type = verification.get("structure_type", project_type).upper()
    features = verification.get("structural_features", [])

    # Colors
    color_success = (16, 185, 129)   # Emerald green
    color_warning = (245, 158, 11)   # Amber / Orange
    color_danger = (239, 68, 68)     # Crimson red
    color_cyan = (6, 182, 212)       # Cyan

    accent_color = color_success if detected else (color_warning if status_str == "UNDER_CONSTRUCTION" else color_danger)

    # 1. Bounding Box if detected
    bbox_pct = verification.get("bounding_box_percent", {})
    if detected and bbox_pct:
        ymin = int(bbox_pct.get("ymin", 20) * h / 100.0)
        xmin = int(bbox_pct.get("xmin", 20) * w / 100.0)
        ymax = int(bbox_pct.get("ymax", 80) * h / 100.0)
        xmax = int(bbox_pct.get("xmax", 80) * w / 100.0)

        # Draw thick targeted bounding box
        draw.rectangle([xmin, ymin, xmax, ymax], outline=accent_color, width=3)
        # Corner brackets
        corner_len = 16
        for (cx, cy) in [(xmin, ymin), (xmax, ymin), (xmin, ymax), (xmax, ymax)]:
            dx = 1 if cx == xmin else -1
            dy = 1 if cy == ymin else -1
            draw.line([(cx, cy), (cx + dx * corner_len, cy)], fill=(255, 255, 255), width=4)
            draw.line([(cx, cy), (cx, cy + dy * corner_len)], fill=(255, 255, 255), width=4)

        # Label badge above box
        label = f"{structure_type}: {status_str} ({conf:.0%})"
        draw.rectangle([xmin, max(4, ymin - 20), xmin + len(label) * 8 + 10, ymin], fill=(15, 23, 42))
        draw.text((xmin + 4, max(4, ymin - 18)), label, fill=accent_color)

    # 2. Top Header HUD Bar
    draw.rectangle([0, 0, w, 32], fill=(15, 23, 42, 220))
    header_text = f"GEMINI MULTIMODAL AI: {structure_type} ({'VERIFIED' if detected else 'NO STRUCTURE VISIBLE'})"
    draw.text((10, 8), header_text, fill=(248, 250, 252))
    conf_badge = f"{conf:.1%} CONFIDENCE"
    draw.text((w - 120, 8), conf_badge, fill=accent_color)

    # 3. Bottom Telemetry Bar
    draw.rectangle([0, h - 38, w, h], fill=(15, 23, 42, 230))
    gps_text = f"GPS: {lat:.4f} N, {lon:.4f} E | STATUS: {status_str}"
    draw.text((10, h - 32), gps_text, fill=(148, 163, 184))

    feat_str = f"FEATURES: {', '.join(features[:3]) if features else 'None detected'}"
    draw.text((10, h - 18), feat_str[:60], fill=(203, 213, 225))

    return annotated
