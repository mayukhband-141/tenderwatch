#!/usr/bin/env python3
"""
scripts/benchmark_stats.py
==========================
Benchmark dataset diagnostics, schema validation, and distribution reporting.

Validates:
1. Required columns: id, name, lat, lon, project_type, claimed_length_m, completion_date,
   ground_truth, source_url, notes, label_confidence, label_source_url, label_date, split.
2. Ground truth integrity: Rows with ground_truth != 'UNKNOWN' MUST have a non-empty source_url or label_source_url.
3. Split integrity: split must be strictly 'DEV' or 'TEST'.
4. Label confidence: must be 'HIGH', 'MEDIUM', or 'LOW'.
5. Warns if TEST split has fewer than 30 rows.
6. Warns if any ground_truth class has fewer than 10 rows.
"""

import sys
import os
import csv
import argparse
from typing import Dict, Any, List, Tuple
from collections import Counter


REQUIRED_COLUMNS = [
    "id", "name", "lat", "lon", "project_type", "claimed_length_m",
    "completion_date", "ground_truth", "source_url", "notes",
    "label_confidence", "label_source_url", "label_date", "split"
]

VALID_GROUND_TRUTHS = {"BUILT", "STALLED", "UNKNOWN"}
VALID_CONFIDENCES = {"HIGH", "MEDIUM", "LOW"}
VALID_SPLITS = {"DEV", "TEST"}


def validate_and_analyze_benchmark(csv_path: str) -> Tuple[bool, List[str], List[str], Dict[str, Any]]:
    """
    Validates CSV schema and business rules.
    Returns (is_valid, error_list, warning_list, stats_dict).
    """
    if not os.path.exists(csv_path):
        return False, [f"Benchmark file not found: {csv_path}"], [], {}

    errors = []
    warnings = []
    rows = []

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []

        # Check required columns
        for col in REQUIRED_COLUMNS:
            if col not in headers:
                errors.append(f"Missing required column: '{col}'")

        if errors:
            return False, errors, warnings, {}

        for row_idx, row in enumerate(reader, start=2):
            row_id = row.get("id", f"Row-{row_idx}")
            gt = (row.get("ground_truth") or "").strip().upper()
            split = (row.get("split") or "").strip().upper()
            conf = (row.get("label_confidence") or "").strip().upper()
            src_url = (row.get("source_url") or "").strip()
            label_src_url = (row.get("label_source_url") or "").strip()

            # Rule 1: Ground truth values
            if gt not in VALID_GROUND_TRUTHS:
                errors.append(f"[{row_id}] Invalid ground_truth '{gt}'. Must be one of {VALID_GROUND_TRUTHS}")

            # Rule 2: Split values
            if split not in VALID_SPLITS:
                errors.append(f"[{row_id}] Invalid split '{split}'. Must be 'DEV' or 'TEST'")

            # Rule 3: Confidence values
            if conf not in VALID_CONFIDENCES:
                errors.append(f"[{row_id}] Invalid label_confidence '{conf}'. Must be 'HIGH', 'MEDIUM', or 'LOW'")

            # Rule 4: Non-UNKNOWN ground truth MUST have verified source URL
            if gt in ("BUILT", "STALLED"):
                effective_url = label_src_url or src_url
                if not effective_url or not effective_url.startswith(("http://", "https://")):
                    errors.append(
                        f"[{row_id}] Row has ground_truth '{gt}' but lacks a valid source URL "
                        f"(source_url='{src_url}', label_source_url='{label_src_url}')"
                    )

            # Rule 5: Coordinates
            try:
                lat = float(row.get("lat", 0))
                lon = float(row.get("lon", 0))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    errors.append(f"[{row_id}] Coordinates out of bounds: ({lat}, {lon})")
            except ValueError:
                errors.append(f"[{row_id}] Invalid lat/lon values: '{row.get('lat')}', '{row.get('lon')}'")

            rows.append(row)

    if errors:
        return False, errors, warnings, {}

    # Aggregations
    total_rows = len(rows)
    split_counts = Counter(r.get("split", "").strip().upper() for r in rows)
    gt_counts = Counter(r.get("ground_truth", "").strip().upper() for r in rows)
    type_counts = Counter(r.get("project_type", "").strip().lower() for r in rows)
    conf_counts = Counter(r.get("label_confidence", "").strip().upper() for r in rows)

    # Warnings for test distribution integrity
    test_count = split_counts.get("TEST", 0)
    if test_count < 30:
        warnings.append(
            f"TEST split has only {test_count} rows (recommended target: >= 30 rows for statistical significance)."
        )

    for gt_class in ("BUILT", "STALLED", "UNKNOWN"):
        c = gt_counts.get(gt_class, 0)
        if c < 10:
            warnings.append(
                f"Class '{gt_class}' has only {c} rows (recommended target: >= 10 rows per class)."
            )

    stats = {
        "total_rows": total_rows,
        "split_counts": dict(split_counts),
        "ground_truth_counts": dict(gt_counts),
        "project_type_counts": dict(type_counts),
        "confidence_counts": dict(conf_counts),
    }

    return True, [], warnings, stats


def print_report(csv_path: str, is_valid: bool, errors: List[str], warnings: List[str], stats: Dict[str, Any]):
    print("=" * 70)
    print(f"       TENDERWATCH BENCHMARK DATASET AUDIT & STATS")
    print(f"       File: {csv_path}")
    print("=" * 70)

    if not is_valid:
        print("\n[FAILED] Benchmark dataset validation errors detected:")
        for e in errors:
            print(f"  - {e}")
        print("=" * 70)
        return

    print("\n[PASSED] Schema & Ground Truth Integrity Validated.")
    print(f"Total Rows: {stats['total_rows']}\n")

    print("--- SPLIT DISTRIBUTION ---")
    for s, cnt in sorted(stats["split_counts"].items()):
        pct = (cnt / stats["total_rows"] * 100) if stats["total_rows"] else 0
        print(f"  {s:<12}: {cnt:>4} ({pct:>5.1f}%)")

    print("\n--- GROUND TRUTH DISTRIBUTION ---")
    for gt, cnt in sorted(stats["ground_truth_counts"].items()):
        pct = (cnt / stats["total_rows"] * 100) if stats["total_rows"] else 0
        print(f"  {gt:<12}: {cnt:>4} ({pct:>5.1f}%)")

    print("\n--- LABEL CONFIDENCE ---")
    for c, cnt in sorted(stats["confidence_counts"].items()):
        pct = (cnt / stats["total_rows"] * 100) if stats["total_rows"] else 0
        print(f"  {c:<12}: {cnt:>4} ({pct:>5.1f}%)")

    print("\n--- PROJECT TYPES ---")
    for pt, cnt in sorted(stats["project_type_counts"].items()):
        pct = (cnt / stats["total_rows"] * 100) if stats["total_rows"] else 0
        print(f"  {pt:<14}: {cnt:>4} ({pct:>5.1f}%)")

    if warnings:
        print("\n[WARNINGS / RECOMMENDATIONS]:")
        for w in warnings:
            print(f"  ! {w}")

    print("\n[POLICY NOTE]:")
    print("  The TEST split is held-out and MUST NEVER be used for hyperparameter or")
    print("  decision-threshold tuning. Only DEV split rows are eligible for calibration.")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Audit and summarize TenderWatch benchmark dataset.")
    parser.add_argument(
        "--input", "-i",
        default="benchmarks/known_projects.csv",
        help="Path to known_projects.csv"
    )
    args = parser.parse_args()

    is_valid, errors, warnings, stats = validate_and_analyze_benchmark(args.input)
    print_report(args.input, is_valid, errors, warnings, stats)
    sys.exit(0 if is_valid else 1)


if __name__ == "__main__":
    main()

