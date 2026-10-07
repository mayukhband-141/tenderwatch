"""
TenderWatch Ollama LLM Extractor.
Extracts structured tender metadata (tender number, project type, location, construction dates, cost)
from unstructured NIT text using local Ollama models (default: gemma3:4b).
Includes deterministic regex fallback if Ollama is unreachable.
"""
import os
import json
import logging
from typing import Dict, Any, Optional
import httpx
from packages.crawler.pdf_parser import parse_tender_pdf

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b")

EXTRACTION_PROMPT = """You are an expert government tender analyst.
Extract structured procurement and geospatial details from the following Indian government tender / NIT notice.

Return ONLY a JSON object with the following exact keys:
- "tender_number": string (e.g. NIT reference or tender ID)
- "title": string (concise project title)
- "project_type": one of ["bridge", "highway", "building", "dam", "solar_farm", "railway", "airport", "industrial", "other"]
- "location_text": string (the specific site name, district, river, or state for geocoding, e.g. "Bhadla, Phalodi, Rajasthan")
- "work_start": string in YYYY-MM-DD format (planned commencement date; if only year given use YYYY-01-01)
- "work_end": string in YYYY-MM-DD format (completion date or calculated from months duration)
- "estimated_value": float (estimated contract value in Indian Rupees; if in Crores, multiply by 10000000; if in Lakhs, multiply by 100000)
- "department": string (issuing agency or ministry)

TENDER DOCUMENT TEXT:
{tender_text}
"""

def extract_tender_with_ollama(
    tender_text: str,
    model: str = OLLAMA_MODEL,
    base_url: str = OLLAMA_BASE_URL,
    timeout_sec: float = 45.0
) -> Dict[str, Any]:
    """
    Calls local Ollama instance to extract structured entities from raw tender text.
    Falls back to regex heuristic extractor if Ollama is offline.
    """
    # Truncate text to avoid exceeding model context if huge
    truncated_text = tender_text[:4000] if len(tender_text) > 4000 else tender_text

    prompt = EXTRACTION_PROMPT.format(tender_text=truncated_text)
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,
            "top_p": 0.9
        }
    }

    try:
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(f"{base_url}/api/generate", json=payload)
            if resp.status_code == 200:
                raw_response = resp.json().get("response", "")
                parsed = json.loads(raw_response)
                logger.info(f"Ollama successfully extracted tender: {parsed.get('tender_number')}")
                return _normalize_extracted_data(parsed)
            else:
                logger.warning(f"Ollama returned HTTP {resp.status_code}, using fallback extractor.")
    except Exception as e:
        logger.warning(f"Ollama call failed ({e}), using fallback parser.")

    # Graceful fallback to regex heuristic parser
    return _fallback_regex_extraction(tender_text)

def _normalize_extracted_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """Ensures consistent fields and types."""
    project_type = str(data.get("project_type", "other")).lower().strip().replace(" ", "_")
    valid_types = ["bridge", "highway", "building", "dam", "solar_farm", "railway", "airport", "industrial", "other"]
    if project_type not in valid_types:
        project_type = "other"

    val = data.get("estimated_value")
    try:
        val = float(val) if val is not None else None
    except (ValueError, TypeError):
        val = None

    return {
        "tender_number": data.get("tender_number") or "TENDER-UNKNOWN",
        "title": data.get("title") or "Infrastructure Project",
        "project_type": project_type,
        "location_text": data.get("location_text") or "",
        "work_start": data.get("work_start"),
        "work_end": data.get("work_end"),
        "estimated_value": val,
        "department": data.get("department") or "Government Department",
        "extraction_method": "ollama_llm"
    }

def _fallback_regex_extraction(text: str) -> Dict[str, Any]:
    """Deterministic regex extraction when Ollama is offline or string is provided."""
    import re
    raw_text = text or ""
    text_lower = raw_text.lower()

    # 1. Tender / NIT number regex
    tender_no_match = re.search(r"(?:NIT|Tender|Notice\s+Inviting\s+Tender|Ref)\s*(?:No\.?|Number|Reference)?[:\s]+([A-Z0-9\/\-_]+)", raw_text, re.IGNORECASE)
    tender_number = tender_no_match.group(1).strip() if tender_no_match else "NIT/LOCAL/001"

    # 2. Project type detection
    project_type = "other"
    if any(k in text_lower for k in ["bridge", "cable-stayed", "flyover", "viaduct"]):
        project_type = "bridge"
    elif any(k in text_lower for k in ["highway", "expressway", "road", "corridor"]):
        project_type = "highway"
    elif any(k in text_lower for k in ["solar", "photovoltaic", "pv plant"]):
        project_type = "solar_farm"
    elif any(k in text_lower for k in ["dam", "barrage", "reservoir", "weir"]):
        project_type = "dam"
    elif any(k in text_lower for k in ["railway", "rail", "metro", "track"]):
        project_type = "railway"
    elif any(k in text_lower for k in ["building", "hospital", "institute", "campus", "aiims"]):
        project_type = "building"

    # 3. Cost extraction
    cost_match = re.search(r"(?:Estimated\s+(?:Cost|Value)|Approx(?:\.|\s+value)|₹|Rs\.?|INR)\s*[:\s]*([0-9,\.]+(?:\s*(?:Crore|Lakh|Cr|L))?)", raw_text, re.IGNORECASE)
    estimated_val = None
    if cost_match:
        try:
            num_clean = re.sub(r"[^\d.]", "", cost_match.group(1))
            if num_clean:
                estimated_val = float(num_clean)
        except Exception:
            pass

    # 4. Title extraction
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    title = lines[0][:120] if lines else "Tender Infrastructure Project"

    # 5. Location extraction
    loc_match = re.search(r"(?:Location|Site|Place|Coordinates|District|State)[:\s]+([A-Za-z0-9,\s\-]+)", raw_text, re.IGNORECASE)
    if not loc_match:
        loc_match = re.search(r"\bat\s+([A-Za-z0-9,\s\-]+?)(?:\.|\n|$)", raw_text, re.IGNORECASE)
    location_text = loc_match.group(1).split("\n")[0].strip() if loc_match else "India"

    return {
        "tender_number": tender_number,
        "title": title,
        "project_type": project_type,
        "location_text": location_text,
        "work_start": "2020-01-01",
        "work_end": "2023-12-31",
        "estimated_value": estimated_val,
        "department": "Public Works Department",
        "extraction_method": "regex_fallback"
    }
