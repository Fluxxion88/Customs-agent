"""Evaluate a benchmark run against ground truth.

Reads a run file (output of run_dataset.py) and computes metrics.
Optionally compares with a baseline file to show deltas.

Usage:
    # Score the latest run
    python -m benchmark.evaluators.score --run latest

    # Score a specific run
    python -m benchmark.evaluators.score --run benchmark/runs/dataset_B_eu_20260427_133820.json

    # Compare with baseline
    python -m benchmark.evaluators.score --run latest --baseline benchmark/baselines/baseline_2026-04-27.json
"""

import argparse
import glob
import json
import os
import sys
from collections import Counter, defaultdict

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def find_latest_run(pattern: str = "dataset_*_eu_*.json") -> str:
    """Find the most recent run file matching the pattern."""
    runs_dir = os.path.join(_REPO_ROOT, "benchmark", "runs")
    candidates = []
    for f in glob.glob(os.path.join(runs_dir, pattern)):
        if f.endswith(".metrics.json"):
            continue
        candidates.append(f)
    if not candidates:
        raise FileNotFoundError(f"No run files found in {runs_dir} matching {pattern}")
    return max(candidates, key=os.path.getmtime)


def compute_metrics(run_data: dict) -> dict:
    """Compute all metrics from a run's results."""
    results = run_data["results"]
    n = len(results)
    if n == 0:
        return {"total_items": 0}

    valid = [r for r in results if r.get("final_code")]
    invalid = [r for r in results if not r.get("final_code")]
    n_valid = len(valid)

    match_chapter = sum(1 for r in valid if r["final_code"][:2] == r["expected_code"][:2])
    match_heading = sum(1 for r in valid if r["final_code"][:4] == r["expected_code"][:4])
    match_subheading = sum(1 for r in valid if r["final_code"][:6] == r["expected_code"][:6])
    match_full = sum(1 for r in valid if r["final_code"] == r["expected_code"])

    verified = [r for r in valid if r.get("status") == "VERIFIED"]
    conflict = [r for r in valid if r.get("status") == "CONFLICT"]
    unverified = [r for r in valid if r.get("status") == "UNVERIFIED"]

    verified_correct = sum(1 for r in verified if r["final_code"] == r["expected_code"])
    conflict_correct = sum(1 for r in conflict if r["final_code"] == r["expected_code"])

    green_false_positive_rate = (
        100.0 * (len(verified) - verified_correct) / len(verified)
        if verified else 0.0
    )
    yellow_precision = (
        100.0 * (len(conflict) - conflict_correct) / len(conflict)
        if conflict else 0.0
    )

    by_chapter = defaultdict(lambda: {"total": 0, "correct_full": 0, "correct_chapter": 0})
    for r in valid:
        ch = r["expected_code"][:2]
        by_chapter[ch]["total"] += 1
        if r["final_code"] == r["expected_code"]:
            by_chapter[ch]["correct_full"] += 1
        if r["final_code"][:2] == r["expected_code"][:2]:
            by_chapter[ch]["correct_chapter"] += 1

    error_pairs = Counter()
    for r in valid:
        if r["final_code"] != r["expected_code"]:
            error_pairs[(r["final_code"], r["expected_code"])] += 1

    return {
        "total_items": n,
        "valid_items": n_valid,
        "invalid_items": len(invalid),

        "headline_accuracy": {
            "exact_match_10digit_pct": round(100.0 * match_full / n_valid, 1) if n_valid else 0.0,
            "match_chapter_2digit_pct": round(100.0 * match_chapter / n_valid, 1) if n_valid else 0.0,
            "match_heading_4digit_pct": round(100.0 * match_heading / n_valid, 1) if n_valid else 0.0,
            "match_subheading_6digit_pct": round(100.0 * match_subheading / n_valid, 1) if n_valid else 0.0,
        },

        "status_reliability": {
            "verified_count": len(verified),
            "verified_accuracy_pct": round(100.0 * verified_correct / len(verified), 1) if verified else 0.0,
            "green_false_positive_rate_pct": round(green_false_positive_rate, 1),
            "conflict_count": len(conflict),
            "conflict_accuracy_pct": round(100.0 * conflict_correct / len(conflict), 1) if conflict else 0.0,
            "yellow_precision_pct": round(yellow_precision, 1),
            "unverified_count": len(unverified),
        },

        "per_chapter": {
            ch: {
                "n": data["total"],
                "exact_match_pct": round(100.0 * data["correct_full"] / data["total"], 1),
                "chapter_match_pct": round(100.0 * data["correct_chapter"] / data["total"], 1),
            }
            for ch, data in sorted(by_chapter.items())
        },

        "top_error_patterns": [
            {
                "agent_code": agent,
                "expected_code": expected,
                "count": cnt,
                "category": _classify_error(agent, expected),
            }
            for (agent, expected), cnt in error_pairs.most_common(20)
        ],
    }


def _classify_error(agent_code: str, expected_code: str) -> str:
    """Categorize an error by where the codes diverge."""
    if not agent_code or not expected_code:
        return "missing"
    if agent_code[:2] != expected_code[:2]:
        return "wrong_chapter"
    if agent_code[:4] != expected_code[:4]:
        return "wrong_heading"
    if agent_code[:6] != expected_code[:6]:
        return "wrong_subheading"
    return "wrong_subcode"


def print_report(run_path: str, metrics: dict, baseline_metrics: dict | None = None):
    """Print human-readable report to stdout."""
    print("=" * 80)
    print(f"BENCHMARK REPORT")
    print("=" * 80)
    print(f"Run file:  {run_path}")
    print(f"Items: {metrics['total_items']} total, {metrics['valid_items']} valid, "
          f"{metrics['invalid_items']} system errors")
    print()

    h = metrics["headline_accuracy"]
    print("--- HEADLINE ACCURACY ---")
    rows = [
        ("Exact match (10 digits)", h["exact_match_10digit_pct"],
         baseline_metrics["headline_accuracy"]["exact_match_10digit_pct"] if baseline_metrics else None),
        ("Chapter (2 digits)", h["match_chapter_2digit_pct"],
         baseline_metrics["headline_accuracy"]["match_chapter_2digit_pct"] if baseline_metrics else None),
        ("Heading (4 digits)", h["match_heading_4digit_pct"],
         baseline_metrics["headline_accuracy"]["match_heading_4digit_pct"] if baseline_metrics else None),
        ("Subheading (6 digits)", h["match_subheading_6digit_pct"],
         baseline_metrics["headline_accuracy"]["match_subheading_6digit_pct"] if baseline_metrics else None),
    ]
    for label, val, base in rows:
        if base is not None:
            delta = val - base
            sign = "+" if delta >= 0 else ""
            arrow = "↑" if delta > 0.5 else "↓" if delta < -0.5 else "≈"
            print(f"  {label:<28} {val:>6.1f}%   (baseline {base:.1f}%, {sign}{delta:.1f} {arrow})")
        else:
            print(f"  {label:<28} {val:>6.1f}%")
    print()

    s = metrics["status_reliability"]
    print("--- STATUS RELIABILITY ---")
    print(f"  VERIFIED rows:   {s['verified_count']}")
    print(f"    accuracy:                {s['verified_accuracy_pct']:.1f}%")
    print(f"    green_false_positive:    {s['green_false_positive_rate_pct']:.1f}%   (lower is better)")
    print(f"  CONFLICT rows:   {s['conflict_count']}")
    print(f"    accuracy:                {s['conflict_accuracy_pct']:.1f}%")
    print(f"    yellow_precision:        {s['yellow_precision_pct']:.1f}%   (higher = correctly flagged)")
    print(f"  UNVERIFIED rows: {s['unverified_count']}   (system errors)")
    print()

    print("--- PER-CHAPTER BREAKDOWN ---")
    print(f"  {'Chapter':<10} {'N':<6} {'Exact':<10} {'Chapter':<10}")
    for ch, data in metrics["per_chapter"].items():
        print(f"  {ch:<10} {data['n']:<6} {data['exact_match_pct']:>5.1f}%    {data['chapter_match_pct']:>5.1f}%")
    print()

    print("--- TOP ERROR PATTERNS (agent → expected) ---")
    for pattern in metrics["top_error_patterns"][:15]:
        cat = pattern["category"]
        cat_label = {
            "wrong_chapter": "!!! wrong chapter",
            "wrong_heading": "wrong heading",
            "wrong_subheading": "wrong subheading",
            "wrong_subcode": "wrong subcode",
            "missing": "missing",
        }.get(cat, cat)
        print(f"  {pattern['agent_code']} -> {pattern['expected_code']}   x{pattern['count']:<3}  [{cat_label}]")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="Run file path or 'latest'")
    ap.add_argument("--baseline", default=None, help="Optional baseline metrics file for comparison")
    args = ap.parse_args()

    if args.run == "latest":
        run_path = find_latest_run()
    else:
        run_path = args.run if os.path.isabs(args.run) else os.path.join(_REPO_ROOT, args.run)

    if not os.path.exists(run_path):
        print(f"Error: run file not found: {run_path}")
        sys.exit(1)

    with open(run_path, "r", encoding="utf-8") as f:
        run_data = json.load(f)

    metrics = compute_metrics(run_data)

    baseline_metrics = None
    if args.baseline:
        baseline_path = args.baseline if os.path.isabs(args.baseline) else os.path.join(_REPO_ROOT, args.baseline)
        if os.path.exists(baseline_path):
            with open(baseline_path, "r", encoding="utf-8") as f:
                baseline_data = json.load(f)
                baseline_metrics = baseline_data.get("metrics", baseline_data)
        else:
            print(f"Warning: baseline file not found: {baseline_path}")

    print_report(run_path, metrics, baseline_metrics)

    metrics_path = run_path.replace(".json", ".metrics.json")
    output = {
        "run_file": os.path.basename(run_path),
        "run_metadata": run_data.get("run_metadata", {}),
        "metrics": metrics,
    }
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"Metrics saved: {metrics_path}")


if __name__ == "__main__":
    main()
