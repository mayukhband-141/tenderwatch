"""
Corrigendum Crawler & Date Drift Tracking Module.
Parses public corrigenda, addenda, and Extension of Time (EOT) notices to track
revised completion dates, scope modifications, and project cancellations.

Guarantees:
- Date drift is chronologically audited.
- Never flags a project before its contractual (or revised) completion date.
"""

import re
import datetime
from typing import Dict, Any, List, Optional
import logging

logger = logging.getLogger("tenderwatch.corrigendum")

DATE_PATTERNS = [
    # YYYY-MM-DD
    r"\b(\d{4}-\d{2}-\d{2})\b",
    # DD-MM-YYYY or DD/MM/YYYY
    r"\b(\d{2})[-/](\d{2})[-/](\d{4})\b",
    # DD Month YYYY (e.g. 31 December 2025)
    r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\b",
]

MONTH_NAMES = {
    "january": "01", "february": "02", "march": "03", "april": "04",
    "may": "05", "june": "06", "july": "07", "august": "08",
    "september": "09", "october": "10", "november": "11", "december": "12"
}


def _normalize_date_str(date_str: str) -> Optional[str]:
    """Normalizes extracted date string to ISO YYYY-MM-DD format."""
    date_str = date_str.strip()
    # Check YYYY-MM-DD
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", date_str)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    # Check DD-MM-YYYY or DD/MM/YYYY
    m = re.match(r"^(\d{2})[-/](\d{2})[-/](\d{4})$", date_str)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"

    # Check DD Month YYYY
    m = re.match(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$", date_str)
    if m:
        day = m.group(1).zfill(2)
        month_name = m.group(2).lower()
        year = m.group(3)
        month = MONTH_NAMES.get(month_name, "01")
        return f"{year}-{month}-{day}"

    return None


def parse_corrigendum_notice(
    text: str,
    base_end_date: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parses raw corrigendum text to extract:
    - Corrigendum number/identifier
    - Revised completion date / Extension of Time (EOT)
    - Scope or alignment modifications
    - Cancellation or retendering notice
    """
    raw_lower = text.lower()

    # 1. Check if text is actually a corrigendum/addendum notice
    is_corrigendum = any(k in raw_lower for k in [
        "corrigendum", "addendum", "amendment", "extension of time",
        "eot", "revised date", "extended up to", "retendered", "cancelled"
    ])

    # 2. Corrigendum Identifier
    corr_num_match = re.search(
        r"(?:corrigendum|addendum|amendment)\s*(?:no\.?|#|order)?\s*[:\-]?\s*([A-Za-z0-9\-_/]+)",
        text,
        re.IGNORECASE
    )
    corrigendum_id = corr_num_match.group(0).strip() if corr_num_match else "Corrigendum"

    # 3. Cancellation / Retendering
    is_cancelled = bool(re.search(r"\b(cancelled|retendered|annulled|withdrawn|scrapped|revoked)\b", raw_lower))
    cancellation_reason = None
    if is_cancelled:
        reason_m = re.search(r"(?:due to|on account of|reason[:\s]+)([^\.\n]+)", text, re.IGNORECASE)
        cancellation_reason = reason_m.group(1).strip() if reason_m else "Administrative reasons"

    # 4. Extension of Time (EOT) and Revised Date
    revised_date: Optional[str] = None
    eot_granted = False
    extension_months: Optional[int] = None

    # Search for explicit revised/extended completion date
    date_lead_matches = re.finditer(
        r"(?:revised|extended|new|extended up to|due date for completion|time of completion extended (?:up to|to))\s*[:\-]?\s*([^\n\.;]+)",
        text,
        re.IGNORECASE
    )
    for lead in date_lead_matches:
        snippet = lead.group(1)
        for pattern in DATE_PATTERNS:
            dm = re.search(pattern, snippet, re.IGNORECASE)
            if dm:
                norm = _normalize_date_str(dm.group(0))
                if norm:
                    revised_date = norm
                    eot_granted = True
                    break
        if revised_date:
            break

    # If date not directly found, check for "+ N months"
    if not revised_date:
        months_match = re.search(r"extended by\s+(\d+)\s*(?:months?|mths?)", raw_lower)
        if months_match:
            extension_months = int(months_match.group(1))
            eot_granted = True
            if base_end_date:
                try:
                    dt = datetime.date.fromisoformat(base_end_date)
                    # Approximate month addition (30 days per month)
                    new_dt = dt + datetime.timedelta(days=extension_months * 30)
                    revised_date = new_dt.isoformat()
                except Exception:
                    pass

    # 5. Scope or Alignment modification
    scope_change = None
    scope_match = re.search(
        r"(?:change of scope|alignment (?:shifted|modified|revised)|repositioned|chainage (?:modified|revised))[:\s]*([^\.\n]+)",
        text,
        re.IGNORECASE
    )
    if scope_match:
        scope_change = scope_match.group(1).strip()

    return {
        "is_corrigendum": is_corrigendum,
        "corrigendum_id": corrigendum_id,
        "is_cancelled": is_cancelled,
        "cancellation_reason": cancellation_reason,
        "eot_granted": eot_granted,
        "revised_completion_date": revised_date,
        "extension_months": extension_months,
        "scope_change": scope_change,
        "raw_snippet": text[:300].strip(),
    }


def aggregate_corrigendum_history(
    corrigenda_list: List[Dict[str, Any]],
    original_completion_date: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Consolidates a list of corrigenda notices into latest contractual status.
    Determines effective completion date, total EOT count, and cancellation flags.
    """
    eot_count = 0
    latest_revised_date = original_completion_date
    is_cancelled = False
    cancellation_reason = None
    scope_changes: List[str] = []
    chronological_history: List[Dict[str, Any]] = []

    for item in corrigenda_list:
        if not item.get("is_corrigendum"):
            continue

        entry = {
            "corrigendum_id": item.get("corrigendum_id", "Corrigendum"),
            "eot_granted": item.get("eot_granted", False),
            "revised_completion_date": item.get("revised_completion_date"),
            "scope_change": item.get("scope_change"),
            "is_cancelled": item.get("is_cancelled", False),
            "snippet": item.get("raw_snippet", ""),
        }
        chronological_history.append(entry)

        if item.get("eot_granted"):
            eot_count += 1
            rev_d = item.get("revised_completion_date")
            if rev_d:
                # If revised date is later than previous, update it
                if latest_revised_date is None or rev_d > latest_revised_date:
                    latest_revised_date = rev_d

        if item.get("is_cancelled"):
            is_cancelled = True
            cancellation_reason = item.get("cancellation_reason")

        if item.get("scope_change"):
            scope_changes.append(item["scope_change"])

    cancellation_status = "cancelled" if is_cancelled else "active"

    return {
        "eot_count": eot_count,
        "original_completion_date": original_completion_date,
        "effective_completion_date": latest_revised_date or original_completion_date,
        "cancellation_status": cancellation_status,
        "cancellation_reason": cancellation_reason,
        "scope_changes": scope_changes,
        "history": chronological_history,
    }
