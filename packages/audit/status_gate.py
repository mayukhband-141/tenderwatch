"""
Contractual Status Check Gate.
Enforces the core defensibility rule:
  "Never flag a project as POTENTIAL_MISMATCH before its scheduled completion date."

Handles Extension of Time (EOT) date drifts and official tender cancellations.
"""

import datetime
from typing import Dict, Any, Optional, Tuple, Union
import logging

logger = logging.getLogger("tenderwatch.status_gate")


def _to_date(val: Optional[Union[str, datetime.date, datetime.datetime]]) -> Optional[datetime.date]:
    if val is None:
        return None
    if isinstance(val, datetime.datetime):
        return val.date()
    if isinstance(val, datetime.date):
        return val
    try:
        return datetime.date.fromisoformat(str(val).split("T")[0])
    except Exception:
        return None


def evaluate_contractual_status(
    work_start: Optional[Union[str, datetime.date]] = None,
    work_end: Optional[Union[str, datetime.date]] = None,
    revised_end: Optional[Union[str, datetime.date]] = None,
    eot_count: int = 0,
    cancellation_status: str = "active",
    current_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """
    Evaluates whether a project is currently within its contractual construction timeline.
    Respects revised dates from approved corrigenda and extensions of time.
    """
    if current_date is None:
        current_date = datetime.date.today()

    d_start = _to_date(work_start)
    d_end = _to_date(work_end)
    d_rev = _to_date(revised_end)

    effective_end = d_rev or d_end

    # 1. Cancelled Tenders
    if str(cancellation_status).lower() in ("cancelled", "retendered", "annulled"):
        return {
            "status_code": "CANCELLED",
            "is_contractually_active": False,
            "effective_completion_date": effective_end.isoformat() if effective_end else None,
            "eot_count": eot_count,
            "status_statement": "STATUS: CONTRACT_CANCELLED (Tender was cancelled or retendered; absence of infrastructure is legally consistent)",
            "can_flag_mismatch": False,
        }

    # 2. Unknown completion date
    if not effective_end:
        return {
            "status_code": "UNKNOWN_DATES",
            "is_contractually_active": True,
            "effective_completion_date": None,
            "eot_count": eot_count,
            "status_statement": "STATUS: UNCONFIRMED_DATES (Contractual completion date not specified; proceeding with baseline observation)",
            "can_flag_mismatch": True,
        }

    # 3. Contractually Active (In Progress)
    if current_date < effective_end:
        days_remaining = (effective_end - current_date).days
        corr_note = f", {eot_count} corrigend{'um' if eot_count == 1 else 'a'} noted" if eot_count > 0 else ""
        return {
            "status_code": "IN_PROGRESS",
            "is_contractually_active": True,
            "effective_completion_date": effective_end.isoformat(),
            "days_remaining": days_remaining,
            "eot_count": eot_count,
            "status_statement": f"STATUS: IN_PROGRESS (scheduled completion {effective_end.isoformat()}{corr_note}, {days_remaining} days remaining)",
            "can_flag_mismatch": False,
        }

    # 4. Overdue (Past Scheduled Completion)
    days_overdue = (current_date - effective_end).days
    corr_note = f", {eot_count} corrigend{'um' if eot_count == 1 else 'a'} noted" if eot_count > 0 else ""
    return {
        "status_code": "OVERDUE",
        "is_contractually_active": False,
        "effective_completion_date": effective_end.isoformat(),
        "days_overdue": days_overdue,
        "eot_count": eot_count,
        "status_statement": f"STATUS: OVERDUE (scheduled completion was {effective_end.isoformat()}{corr_note}, {days_overdue} days past target)",
        "can_flag_mismatch": True,
    }


def enforce_status_check_gate(
    preliminary_verdict: str,
    status_info: Dict[str, Any],
    structure_detected: bool = False,
    completion_status: str = "unknown",
) -> Tuple[str, str]:
    """
    Applies the status check gate to ensure no active project is flagged as POTENTIAL_MISMATCH.
    Returns (guarded_verdict, justification_string).
    """
    can_flag = status_info.get("can_flag_mismatch", True)
    status_code = status_info.get("status_code", "UNKNOWN_DATES")
    effective_date = status_info.get("effective_completion_date", "scheduled date")

    # If already consistent, keep it
    if preliminary_verdict in ("CONSISTENT", "LIKELY CONSISTENT"):
        return preliminary_verdict, "Satellite observations consistent with tender specifications."

    # If tender was cancelled, absence of structure is expected
    if status_code == "CANCELLED":
        return "INCONCLUSIVE", (
            "Tender was officially cancelled or retendered. "
            "Absence of physical infrastructure is legally consistent with contract cancellation."
        )

    # If project is active (current_date < completion_date), never flag as POTENTIAL_MISMATCH
    norm_verdict = preliminary_verdict.replace(" ", "_")
    if not can_flag and norm_verdict == "POTENTIAL_MISMATCH":
        guarded_verdict = "INCONCLUSIVE"
        justification = (
            f"Cannot claim mismatch before contractual completion date ({effective_date}). "
            f"Project remains legally in progress under active execution timeline. "
            f"Absence of a completed structure does not constitute a defect or mismatch."
        )
        return guarded_verdict, justification

    return preliminary_verdict, "Contractual due date has elapsed."
