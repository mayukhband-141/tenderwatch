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
Extract structured procurement, topological and engineering details from the following government tender / NIT notice.

Return ONLY a JSON object with the following exact keys:
- "tender_number": string (e.g. NIT reference or tender ID)
- "title": string (concise project title)
- "project_type": one of ["bridge", "highway", "building", "dam", "solar_farm", "railway", "airport", "industrial", "other"]
- "subtype": string (e.g. "bridge", "flyover", "rob", "rub", "underpass", "culvert", "viaduct", "barrage", "expressway", "hospital", "general")
- "crosses_kind": one of ["river", "rail", "road", "canal", "none"] (what does this structure physically span/cross? e.g. "bridge over river" -> "river", "ROB" -> "rail", "flyover over bypass" -> "road")
- "crosses_name": string or null (name of waterbody, railway line, or road crossed, e.g. "River Ganga", "Northern Railway")
- "length_m": float or null (total physical length in meters; convert km to meters if given)
- "lanes": integer or null (e.g. 2, 4, 6, 8)
- "location_text": string (specific site name, district, river corridor, or state for geocoding)
- "location_hints": list of strings (keywords, district names, landmarks, river basins)
- "work_start": string in YYYY-MM-DD format (planned commencement date; if only year given use YYYY-01-01)
- "work_end": string in YYYY-MM-DD format (completion date or calculated from months duration)
- "estimated_value": float (estimated contract value in local currency; if in Crores, multiply by 10000000; if in Lakhs, multiply by 100000)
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
    """Ensures consistent fields and types, adding the structured claims spec."""
    project_type = str(data.get("project_type", "other")).lower().strip().replace(" ", "_")
    valid_types = ["bridge", "highway", "building", "dam", "solar_farm", "railway", "airport", "industrial", "other"]
    if project_type not in valid_types:
        project_type = "other"

    val = data.get("estimated_value")
    try:
        val = float(val) if val is not None else None
    except (ValueError, TypeError):
        val = None

    # Subtype and Crosses normalization
    subtype = str(data.get("subtype", "general")).lower().strip()
    crosses_kind = str(data.get("crosses_kind", "none")).lower().strip()
    if crosses_kind not in ("river", "rail", "road", "canal", "none"):
        if project_type == "bridge":
            crosses_kind = "river"
        else:
            crosses_kind = "none"

    crosses_name = data.get("crosses_name")
    if crosses_name:
        crosses_name = str(crosses_name).strip()

    length_m = data.get("length_m")
    try:
        length_m = float(length_m) if length_m is not None else None
    except (ValueError, TypeError):
        length_m = None

    lanes = data.get("lanes")
    try:
        lanes = int(lanes) if lanes is not None else None
    except (ValueError, TypeError):
        lanes = None

    hints = data.get("location_hints")
    if isinstance(hints, list):
        location_hints = [str(h).strip() for h in hints if h]
    elif isinstance(hints, str):
        location_hints = [h.strip() for h in hints.split(",") if h.strip()]
    else:
        location_hints = []

    claims_spec = {
        "type": project_type,
        "subtype": subtype,
        "crosses": {
            "kind": crosses_kind,
            "name": crosses_name
        },
        "length_m": length_m,
        "lanes": lanes,
        "location_hints": location_hints,
        "dates": {
            "work_start": data.get("work_start"),
            "work_end": data.get("work_end")
        },
        "cost": {
            "estimated_value": val,
            "currency": "INR"
        }
    }

    return {
        "tender_number": data.get("tender_number") or "TENDER-UNKNOWN",
        "title": data.get("title") or "Infrastructure Project",
        "project_type": project_type,
        "location_text": data.get("location_text") or "",
        "work_start": data.get("work_start"),
        "work_end": data.get("work_end"),
        "estimated_value": val,
        "department": data.get("department") or "Government Department",
        "extraction_method": "ollama_llm",
        "claims_spec": claims_spec
    }

def _fallback_regex_extraction(text: str) -> Dict[str, Any]:
    """Deterministic regex extraction when Ollama is offline or string is provided."""
    import re
    raw_text = text or ""
    text_lower = raw_text.lower()

    # 1. Tender / NIT number regex
    tender_no_match = re.search(r"(?:NIT|Tender|Notice\s+Inviting\s+Tender|Ref)\s*(?:No\.?|Number|Reference)?[:\s]+([A-Z0-9\/\-_]+)", raw_text, re.IGNORECASE)
    tender_number = tender_no_match.group(1).strip() if tender_no_match else "NIT/LOCAL/001"

    # 2. Subtype & Project Type Detection
    project_type = "other"
    subtype = "general"
    crosses_kind = "none"
    crosses_name = None

    # Check for ROB (Road Over Bridge / Railway Over Bridge)
    if any(k in text_lower for k in ["rob", "road over bridge", "rail over bridge", "railway over bridge"]):
        project_type = "bridge"
        subtype = "rob"
        crosses_kind = "rail"
    elif any(k in text_lower for k in ["rub", "road under bridge", "rail under bridge", "railway under bridge"]):
        project_type = "bridge"
        subtype = "rub"
        crosses_kind = "rail"
    elif any(k in text_lower for k in ["flyover", "elevated corridor", "elevated road"]):
        project_type = "bridge"
        subtype = "flyover"
        crosses_kind = "road"
    elif "underpass" in text_lower:
        project_type = "bridge"
        subtype = "underpass"
        crosses_kind = "road"
    elif "culvert" in text_lower:
        project_type = "bridge"
        subtype = "culvert"
        crosses_kind = "canal"
    elif any(k in text_lower for k in ["bridge", "cable-stayed", "viaduct"]):
        project_type = "bridge"
        subtype = "bridge"
        crosses_kind = "river"
    elif any(k in text_lower for k in ["highway", "expressway", "road", "corridor"]):
        project_type = "highway"
        subtype = "expressway" if "expressway" in text_lower else "highway"
        crosses_kind = "none"
    elif any(k in text_lower for k in ["solar", "photovoltaic", "pv plant"]):
        project_type = "solar_farm"
        subtype = "solar_farm"
        crosses_kind = "none"
    elif any(k in text_lower for k in ["dam", "barrage", "reservoir", "weir"]):
        project_type = "dam"
        subtype = "barrage" if "barrage" in text_lower else "dam"
        crosses_kind = "river"
    elif any(k in text_lower for k in ["railway", "rail", "metro", "track"]):
        project_type = "railway"
        subtype = "railway"
        crosses_kind = "none"
    elif any(k in text_lower for k in ["building", "hospital", "institute", "campus", "aiims"]):
        project_type = "building"
        subtype = "hospital" if "hospital" in text_lower or "aiims" in text_lower else "building"
        crosses_kind = "none"

    # 3. Detect crossing name
    KNOWN_RIVERS = ["ganga", "ganges", "yamuna", "godavari", "chenab", "narmada", "brahmaputra", "hooghly", "krishna", "cauvery", "kaveri", "tapi", "beas", "sutlej", "jhelum", "ravi", "mahanadi", "kosi", "ghaghara"]
    for r in KNOWN_RIVERS:
        if r in text_lower:
            crosses_name = r.capitalize()
            if crosses_kind in ("river", "none"):
                crosses_kind = "river"
            break

    if not crosses_name:
        crossing_pattern = re.search(r"(?:across|over)\s+(?:river\s+|canal\s+|railway\s+|road\s+)?([A-Za-z0-9\s\-]+?)(?:\s+(?:river|bridge|corridor|spur|at|in|,|\.|\n)|$)", raw_text, re.IGNORECASE)
        if crossing_pattern:
            name_cand = crossing_pattern.group(1).strip()
            if len(name_cand) > 2 and len(name_cand) < 40:
                crosses_name = name_cand

    # 4. Extract Length in meters
    length_m = None
    len_km_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:km|kms|kilometres?|kilometers?)\b", raw_text, re.IGNORECASE)
    if len_km_match:
        try:
            length_m = round(float(len_km_match.group(1)) * 1000.0, 1)
        except Exception:
            pass
    else:
        len_m_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|meters?|metres?)\b", raw_text, re.IGNORECASE)
        if len_m_match:
            try:
                length_m = round(float(len_m_match.group(1)), 1)
            except Exception:
                pass

    # 5. Extract Lanes
    lanes = None
    lane_match = re.search(r"(\d+)[-\s]*lane\b", raw_text, re.IGNORECASE)
    if lane_match:
        try:
            lanes = int(lane_match.group(1))
        except Exception:
            pass

    # 6. Cost extraction
    cost_match = re.search(r"(?:Estimated\s+(?:Cost|Value)|Approx(?:\.|\s+value)|₹|Rs\.?|INR)\s*[:\s]*([0-9,\.]+(?:\s*(?:Crore|Lakh|Cr|L))?)", raw_text, re.IGNORECASE)
    estimated_val = None
    if cost_match:
        try:
            val_str = cost_match.group(1).lower()
            num_clean = re.sub(r"[^\d.]", "", val_str)
            if num_clean:
                base_num = float(num_clean)
                if "crore" in val_str or "cr" in val_str:
                    estimated_val = base_num * 10000000.0
                elif "lakh" in val_str or "l" in val_str:
                    estimated_val = base_num * 100000.0
                else:
                    estimated_val = base_num
        except Exception:
            pass

    # 7. Dates extraction
    start_date = "2020-01-01"
    end_date = "2023-12-31"
    start_match = re.search(r"(?:Start|Commencement|Awarded)[:\s]*([0-9]{4}-[0-9]{2}-[0-9]{2})", raw_text, re.IGNORECASE)
    if start_match:
        start_date = start_match.group(1)
    end_match = re.search(r"(?:End|Completion|Due)[:\s]*([0-9]{4}-[0-9]{2}-[0-9]{2})", raw_text, re.IGNORECASE)
    if end_match:
        end_date = end_match.group(1)

    # 8. Title extraction
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    title = lines[0][:120] if lines else "Tender Infrastructure Project"

    # 9. Location extraction
    loc_match = re.search(r"(?:Location|Site|Place|Coordinates|District|State)[:\s]+([A-Za-z0-9,\s\-]+)", raw_text, re.IGNORECASE)
    if not loc_match:
        loc_match = re.search(r"\bat\s+([A-Za-z0-9,\s\-]+?)(?:\.|\n|$)", raw_text, re.IGNORECASE)
    location_text = loc_match.group(1).split("\n")[0].strip() if loc_match else "India"

    location_hints = [token.strip() for token in re.split(r"[,/]", location_text) if len(token.strip()) > 2]
    if crosses_name and crosses_name not in location_hints:
        location_hints.append(crosses_name)

    claims_spec = {
        "type": project_type,
        "subtype": subtype,
        "crosses": {
            "kind": crosses_kind,
            "name": crosses_name
        },
        "length_m": length_m,
        "lanes": lanes,
        "location_hints": location_hints,
        "dates": {
            "work_start": start_date,
            "work_end": end_date
        },
        "cost": {
            "estimated_value": estimated_val,
            "currency": "INR"
        }
    }

    return {
        "tender_number": tender_number,
        "title": title,
        "project_type": project_type,
        "location_text": location_text,
        "work_start": start_date,
        "work_end": end_date,
        "estimated_value": estimated_val,
        "department": "Public Works Department",
        "extraction_method": "regex_fallback",
        "claims_spec": claims_spec
    }


def parse_claims_from_text(text: str) -> "ClaimsSpec":
    """
    Parses raw tender title or text and returns a strongly-typed ClaimsSpec instance.
    Uses regex fallback extractor to guarantee zero-latency local parsing.
    """
    from packages.schemas.claims_spec import ClaimsSpec, CrossesSpec, DatesSpec, CostSpec
    extracted = _fallback_regex_extraction(text)
    raw = extracted.get("claims_spec", {})
    crosses_d = raw.get("crosses", {})
    dates_d = raw.get("dates", {})
    cost_d = raw.get("cost", {})

    return ClaimsSpec(
        type=raw.get("type", "other"),
        subtype=raw.get("subtype", "general"),
        crosses=CrossesSpec(
            kind=crosses_d.get("kind", "none"),
            name=crosses_d.get("name")
        ),
        length_m=raw.get("length_m"),
        lanes=raw.get("lanes"),
        location_hints=raw.get("location_hints", []),
        dates=DatesSpec(
            work_start=dates_d.get("work_start"),
            work_end=dates_d.get("work_end")
        ),
        cost=CostSpec(
            estimated_value=cost_d.get("estimated_value"),
            currency=cost_d.get("currency", "INR")
        )
    )

