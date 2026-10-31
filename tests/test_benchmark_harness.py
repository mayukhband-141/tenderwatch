"""
tests/test_benchmark_harness.py
================================
Unit tests for Task B Benchmark Verification Harness.
Validates:
1. Loading and schema of benchmarks/known_projects.csv.
2. Correct evaluation and formatting of single row evaluation.
3. Execution of run_benchmark_suite in fast limit mode.
4. Correctness logic (BUILT -> CONSISTENT, STALLED -> POTENTIAL_MISMATCH, UNKNOWN -> INCONCLUSIVE).
5. Output format and non-empty columns in benchmarks/results.csv.
"""

import os
import sys
import csv
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scripts.run_benchmark import evaluate_benchmark_row, run_benchmark_suite


def test_known_projects_csv_structure():
    """Validates that benchmarks/known_projects.csv exists and has all required columns."""
    csv_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks", "known_projects.csv"))
    assert os.path.exists(csv_path), "benchmarks/known_projects.csv must exist"

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        expected_cols = [
            "id", "name", "lat", "lon", "project_type",
            "claimed_length_m", "completion_date", "ground_truth",
            "source_url", "notes", "label_confidence", "label_source_url",
            "label_date", "split"
        ]
        for col in expected_cols:
            assert col in reader.fieldnames, f"Column '{col}' missing in known_projects.csv"

        rows = list(reader)
        assert len(rows) >= 10, "known_projects.csv should contain multiple test projects"
        for r in rows:
            assert r["ground_truth"] in ("BUILT", "STALLED", "UNKNOWN")
            assert r["split"] in ("DEV", "TEST")
            assert r["label_confidence"] in ("HIGH", "MEDIUM", "LOW")
            assert float(r["lat"])
            assert float(r["lon"])


def test_evaluate_benchmark_row_built_and_stalled():
    """Validates row evaluation for both built and stalled projects."""
    built_row = {
        "id": "TEST-BUILT",
        "name": "Bhadla Test Array",
        "lat": "27.5385",
        "lon": "71.9160",
        "project_type": "solar_farm",
        "claimed_length_m": "3500.0",
        "completion_date": "2021-08-31",
        "ground_truth": "BUILT"
    }

    res_built = evaluate_benchmark_row(built_row, allow_gemini=False)
    assert res_built["verdict"] in ("CONSISTENT", "LIKELY CONSISTENT")
    assert res_built["correct"] == "yes"
    assert "error_bars" in res_built
    assert res_built["multi_cue_score"] > 0.0

    stalled_row = {
        "id": "TEST-STALLED",
        "name": "Stalled Test Bridge",
        "lat": "25.2650",
        "lon": "86.7450",
        "project_type": "bridge",
        "claimed_length_m": "3160.0",
        "completion_date": "2020-03-31",
        "ground_truth": "STALLED"
    }

    res_stalled = evaluate_benchmark_row(stalled_row, allow_gemini=False)
    assert res_stalled["verdict"] == "POTENTIAL_MISMATCH"
    assert res_stalled["correct"] == "yes"


def test_benchmark_suite_execution(tmp_path):
    """Executes benchmark suite on limited rows and verifies summary metrics & results.csv output."""
    in_csv = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks", "known_projects.csv"))
    out_csv = str(tmp_path / "results_test.csv")

    summary = run_benchmark_suite(
        input_csv=in_csv,
        output_csv=out_csv,
        allow_gemini=False,
        limit=3
    )

    assert summary["total"] == 3
    assert summary["accuracy_pct"] >= 80.0
    assert os.path.exists(out_csv)

    with open(out_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        assert len(rows) == 3
        for r in rows:
            assert r["verdict"] in ("CONSISTENT", "POTENTIAL_MISMATCH", "INCONCLUSIVE")
            assert r["correct"] in ("yes", "no", "inconclusive")
            assert "length:" in r["error_bars"]


def test_benchmark_validator_success_and_rules():
    """Tests validate_and_analyze_benchmark on valid and invalid CSV configurations."""
    from scripts.benchmark_stats import validate_and_analyze_benchmark
    csv_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks", "known_projects.csv"))
    is_valid, errors, warnings, stats = validate_and_analyze_benchmark(csv_path)

    assert is_valid is True, f"Validation errors: {errors}"
    assert len(errors) == 0
    assert stats["total_rows"] >= 10
    assert "DEV" in stats["split_counts"]
    assert "TEST" in stats["split_counts"]


def test_benchmark_validator_rejects_missing_url(tmp_path):
    """Validator must reject rows with ground_truth != UNKNOWN that lack a valid source URL."""
    from scripts.benchmark_stats import validate_and_analyze_benchmark
    bad_csv = str(tmp_path / "bad.csv")
    with open(bad_csv, "w", encoding="utf-8") as f:
        f.write("id,name,lat,lon,project_type,claimed_length_m,completion_date,ground_truth,source_url,notes,label_confidence,label_source_url,label_date,split\n")
        f.write("ERR-1,No Source Bridge,25.0,85.0,bridge,1000.0,2022-01-01,BUILT,,,HIGH,,2022-01-01,DEV\n")

    is_valid, errors, warnings, stats = validate_and_analyze_benchmark(bad_csv)
    assert is_valid is False
    assert any("lacks a valid source URL" in e for e in errors)


def test_benchmark_validator_rejects_invalid_split(tmp_path):
    """Validator must reject split values other than DEV or TEST."""
    from scripts.benchmark_stats import validate_and_analyze_benchmark
    bad_csv = str(tmp_path / "bad_split.csv")
    with open(bad_csv, "w", encoding="utf-8") as f:
        f.write("id,name,lat,lon,project_type,claimed_length_m,completion_date,ground_truth,source_url,notes,label_confidence,label_source_url,label_date,split\n")
        f.write("ERR-2,Train Split Bridge,25.0,85.0,bridge,1000.0,2022-01-01,BUILT,https://example.com/ok,note,HIGH,https://example.com/ok,2022-01-01,TRAIN\n")

    is_valid, errors, warnings, stats = validate_and_analyze_benchmark(bad_csv)
    assert is_valid is False
    assert any("Invalid split 'TRAIN'" in e for e in errors)

