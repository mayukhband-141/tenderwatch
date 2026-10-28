import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import datetime
import pytest
from fastapi.testclient import TestClient

from packages.crawler.corrigendum_tracker import parse_corrigendum_notice, aggregate_corrigendum_history
from packages.audit.status_gate import evaluate_contractual_status, enforce_status_check_gate
from packages.cv.scoring import calculate_verification_scores
from apps.api.main import app

client = TestClient(app)


def test_parse_corrigendum_explicit_date():
    """Extracts explicit revised completion date from Corrigendum notice."""
    text = (
        "National Highways Authority of India\n"
        "Corrigendum No. 02\n"
        "Reference Tender No: NHAI-VME-PKG-IX-2021-44\n"
        "In continuation to NIT, the revised completion date is extended up to 2026-12-31.\n"
        "All other terms and conditions remain unaltered."
    )
    res = parse_corrigendum_notice(text)
    assert res["is_corrigendum"] is True
    assert res["eot_granted"] is True
    assert res["revised_completion_date"] == "2026-12-31"
    assert res["is_cancelled"] is False


def test_parse_corrigendum_relative_months():
    """Calculates revised date when extension is specified in months."""
    text = (
        "Addendum-I: Due to monsoon delays, the time of completion is extended by 6 months.\n"
        "Change of scope: Alignment shifted 250m eastward."
    )
    res = parse_corrigendum_notice(text, base_end_date="2024-01-01")
    assert res["is_corrigendum"] is True
    assert res["eot_granted"] is True
    assert res["extension_months"] == 6
    assert res["revised_completion_date"] is not None
    assert "2024-" in res["revised_completion_date"]
    assert res["scope_change"] is not None
    assert "250m" in res["scope_change"]


def test_parse_corrigendum_cancellation():
    """Detects official tender cancellation notice."""
    text = "Public Works Department Notice: The tender is cancelled due to administrative reasons."
    res = parse_corrigendum_notice(text)
    assert res["is_corrigendum"] is True
    assert res["is_cancelled"] is True
    assert "administrative" in res["cancellation_reason"].lower()


def test_status_gate_prevents_mismatch_before_completion():
    """
    CRITICAL RULE: A project CANNOT be flagged as POTENTIAL_MISMATCH
    before its scheduled or revised completion date.
    """
    future_date = datetime.date(2028, 12, 31)
    status_info = evaluate_contractual_status(
        work_start="2023-01-01",
        work_end=future_date.isoformat(),
        eot_count=1,
        current_date=datetime.date(2026, 10, 1)
    )
    assert status_info["is_contractually_active"] is True
    assert status_info["can_flag_mismatch"] is False
    assert "IN_PROGRESS" in status_info["status_statement"]

    # Even with 0 structure detected and low score, verdict is demoted from POTENTIAL MISMATCH
    verdict, justification = enforce_status_check_gate(
        preliminary_verdict="POTENTIAL MISMATCH",
        status_info=status_info,
        structure_detected=False
    )
    assert verdict == "INCONCLUSIVE"
    assert "Cannot claim mismatch before contractual completion date" in justification


def test_calculate_verification_scores_with_active_contractual_status():
    """calculate_verification_scores automatically guards verdict if project is active."""
    future_date = datetime.date(2029, 6, 30)
    scores = calculate_verification_scores(
        project_type="bridge",
        structure_verification={"structure_detected": False, "completion_status": "none", "confidence_score": 0.8},
        has_before_imagery=True,
        has_during_imagery=True,
        has_after_imagery=True,
        work_start="2023-01-01",
        work_end=future_date.isoformat(),
        current_date=datetime.date(2026, 10, 1)
    )
    # Because future_date > current_date, preliminary POTENTIAL MISMATCH must become INCONCLUSIVE
    assert scores["verdict"] == "INCONCLUSIVE"
    assert scores["contractual_status"]["is_contractually_active"] is True
    assert "IN_PROGRESS" in scores["contractual_status"]["status_statement"]


def test_corrigendum_api_endpoints():
    """Tests GET and POST corrigenda API endpoints on seeded tender."""
    # Ensure seeded
    client.post("/api/seed")

    # 1. Fetch initial status
    resp = client.get("/api/tenders/1/corrigenda")
    assert resp.status_code == 200
    data = resp.json()
    assert "contractual_status" in data

    # 2. Apply Corrigendum notice with revised completion date
    notice = (
        "Corrigendum No. 3: Tender NHAI-HQ-EC-PATNA-2022-09\n"
        "Revised completion date extended up to 2029-12-31 on account of flood mitigation."
    )
    apply_resp = client.post("/api/tenders/1/corrigenda/apply", params={"notice_text": notice})
    assert apply_resp.status_code == 200
    applied_data = apply_resp.json()
    assert applied_data["status"] == "applied"
    assert applied_data["aggregated_status"]["effective_completion_date"] == "2029-12-31"

    # 3. Verify tender is now updated with revised date
    check_resp = client.get("/api/tenders/1/corrigenda")
    assert check_resp.status_code == 200
    updated_data = check_resp.json()
    assert updated_data["revised_completion_date"] == "2029-12-31"
    assert updated_data["eot_count"] >= 1
