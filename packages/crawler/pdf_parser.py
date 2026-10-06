"""
PDF Document Extraction Spike (Section 8 & Sprint B4).
Extracts raw text and identifies key tender attributes (tender number, value, dates, location)
from government Notice Inviting Tender (NIT) PDF documents using PyMuPDF.
"""
import re
import logging
from typing import Dict, Any, Optional
import fitz # PyMuPDF

logger = logging.getLogger(__name__)

def extract_text_from_pdf(path_or_stream) -> str:
    """
    Extracts all text pages from a PDF file path or byte buffer.
    """
    text_content = []
    if isinstance(path_or_stream, bytes):
        doc = fitz.open(stream=path_or_stream, filetype="pdf")
    else:
        doc = fitz.open(path_or_stream)

    for page_idx in range(len(doc)):
        page = doc.load_page(page_idx)
        text_content.append(page.get_text())

    return "\n".join(text_content)

def parse_tender_pdf(path_or_stream) -> Dict[str, Any]:
    """
    Extracts structured fields from an NIT PDF text:
    - Tender / NIT Number
    - Estimated Cost
    - Work Duration / Dates
    - Keywords for project type (bridge, highway, solar, building, dam)
    """
    raw_text = extract_text_from_pdf(path_or_stream)
    
    # 1. Tender / NIT number regex
    tender_no_match = re.search(r"(?:NIT|Tender|Notice\s+Inviting\s+Tender)\s*(?:No\.?|Number|Reference)?[:\s]+([A-Z0-9\/\-_]+)", raw_text, re.IGNORECASE)
    tender_number = tender_no_match.group(1).strip() if tender_no_match else None

    # 2. Estimated cost regex (INR, Crores, Lakhs, Rs.)
    cost_match = re.search(r"(?:Estimated\s+(?:Cost|Value)|Approx(?:\.|\s+value))[:\s]*(?:Rs\.?|INR)?\s*([0-9,\.]+(?:\s*(?:Crore|Lakh|Cr|L))?)", raw_text, re.IGNORECASE)
    estimated_cost_str = cost_match.group(1).strip() if cost_match else None

    # 3. Project type detection
    text_lower = raw_text.lower()
    project_type = "other"
    if any(k in text_lower for k in ["bridge", "cable-stayed", "flyover", "viaduct"]):
        project_type = "bridge"
    elif any(k in text_lower for k in ["highway", "expressway", "road", "corridor"]):
        project_type = "highway"
    elif any(k in text_lower for k in ["solar", "photovoltaic", "pv plant"]):
        project_type = "solar_farm"
    elif any(k in text_lower for k in ["dam", "barrage", "reservoir", "weir"]):
        project_type = "dam"
    elif any(k in text_lower for k in ["railway", "metro", "track", "gauge"]):
        project_type = "railway"
    elif any(k in text_lower for k in ["building", "hospital", "institute", "campus"]):
        project_type = "building"

    return {
        "tender_number": tender_number,
        "estimated_cost_raw": estimated_cost_str,
        "inferred_project_type": project_type,
        "total_char_count": len(raw_text),
        "raw_text_preview": raw_text[:500] if raw_text else ""
    }
