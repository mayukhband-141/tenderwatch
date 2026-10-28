"""
Gemini Call Logger & Usage Accounting.
Tracks timestamp, caller, tile hash, model, token usage, latency, and cache hits.
Provides summary analytics for /debug/usage.
"""
import os
import json
import time
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import deque
import logging

logger = logging.getLogger("tenderwatch.gemini_logger")

CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "cache", "gemini"))
os.makedirs(CACHE_DIR, exist_ok=True)

# In-memory circular buffer for recent calls (keep last 200 calls)
MAX_CALLS_HISTORY = 200
_call_history = deque(maxlen=MAX_CALLS_HISTORY)

# Model pricing table per 1M tokens (USD estimate for cost control audit)
MODEL_PRICING = {
    "gemini-1.5-flash": {"input_per_m": 0.075, "output_per_m": 0.30},
    "gemini-flash-lite-latest": {"input_per_m": 0.05, "output_per_m": 0.20},
    "gemini-3.8-flash": {"input_per_m": 0.10, "output_per_m": 0.40},
    "gemini-flash-latest": {"input_per_m": 0.075, "output_per_m": 0.30},
    "gemini-1.5-pro": {"input_per_m": 1.25, "output_per_m": 5.00},
}

def compute_gemini_cache_key(tile_bytes: bytes, zoom: int, prompt: str, model: str) -> str:
    """Computes SHA-256 hash across tile bytes, zoom, prompt, and model for strict cache deduplication."""
    hasher = hashlib.sha256()
    hasher.update(tile_bytes)
    hasher.update(str(zoom).encode("utf-8"))
    hasher.update(prompt.strip().encode("utf-8"))
    hasher.update(model.strip().encode("utf-8"))
    return hasher.hexdigest()

def get_cached_gemini_response(cache_key: str) -> Optional[Dict[str, Any]]:
    """Returns cached response dict if available on disk."""
    cache_path = os.path.join(CACHE_DIR, f"{cache_key}.json")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data
        except Exception as e:
            logger.debug(f"Failed to load cache entry {cache_key}: {e}")
    return None

def save_cached_gemini_response(cache_key: str, response_data: Dict[str, Any]):
    """Saves Gemini response dict to disk cache."""
    cache_path = os.path.join(CACHE_DIR, f"{cache_key}.json")
    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(response_data, f, indent=2)
    except Exception as e:
        logger.warning(f"Failed to write cache entry {cache_key}: {e}")

def log_gemini_call(
    caller: str,
    tile_hash: str,
    model: str,
    prompt_tokens: int = 0,
    candidate_tokens: int = 0,
    cached: bool = False,
    latency_ms: float = 0.0,
    status: str = "success",
    error_msg: Optional[str] = None
) -> Dict[str, Any]:
    """Records a Gemini API call event with tokens, latency, caller, and cache hit state."""
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "caller": caller,
        "tile_hash": tile_hash,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "candidate_tokens": candidate_tokens,
        "total_tokens": prompt_tokens + candidate_tokens,
        "cached": cached,
        "latency_ms": round(latency_ms, 2),
        "status": status,
        "error": error_msg
    }
    _call_history.append(entry)
    logger.info(
        f"[GeminiLogger] caller={caller} model={model} cached={cached} "
        f"tokens={entry['total_tokens']} latency={latency_ms:.1f}ms status={status}"
    )
    return entry

def get_gemini_usage_summary() -> Dict[str, Any]:
    """Computes aggregated usage metrics, token totals, cost estimates, and cache hit ratio."""
    calls = list(_call_history)
    total_calls = len(calls)
    cache_hits = sum(1 for c in calls if c.get("cached"))
    api_calls = total_calls - cache_hits
    
    total_prompt_tokens = sum(c.get("prompt_tokens", 0) for c in calls)
    total_candidate_tokens = sum(c.get("candidate_tokens", 0) for c in calls)
    total_tokens = total_prompt_tokens + total_candidate_tokens

    calls_by_model: Dict[str, int] = {}
    calls_by_caller: Dict[str, int] = {}
    estimated_cost_usd = 0.0

    for c in calls:
        m = c.get("model", "unknown")
        calls_by_model[m] = calls_by_model.get(m, 0) + 1
        clr = c.get("caller", "unknown")
        calls_by_caller[clr] = calls_by_caller.get(clr, 0) + 1

        # Calculate cost for non-cached calls
        if not c.get("cached"):
            pricing = MODEL_PRICING.get(m, {"input_per_m": 0.075, "output_per_m": 0.30})
            in_cost = (c.get("prompt_tokens", 0) / 1_000_000.0) * pricing["input_per_m"]
            out_cost = (c.get("candidate_tokens", 0) / 1_000_000.0) * pricing["output_per_m"]
            estimated_cost_usd += (in_cost + out_cost)

    cache_hit_rate = (cache_hits / total_calls * 100.0) if total_calls > 0 else 0.0

    return {
        "total_calls": total_calls,
        "api_calls": api_calls,
        "cache_hits": cache_hits,
        "cache_hit_rate_pct": round(cache_hit_rate, 1),
        "total_tokens": total_tokens,
        "prompt_tokens": total_prompt_tokens,
        "candidate_tokens": total_candidate_tokens,
        "estimated_cost_usd": round(estimated_cost_usd, 6),
        "calls_by_model": calls_by_model,
        "calls_by_caller": calls_by_caller,
        "recent_calls": calls[-25:]
    }

def clear_gemini_usage_history():
    """Clears in-memory call history (useful in tests)."""
    _call_history.clear()
