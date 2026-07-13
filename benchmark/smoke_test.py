"""Smoke test: run classification 3x on identical inputs, measure between-run consistency.

Purpose: baseline measurement of stochasticity BEFORE we make determinism fixes.
Re-run this same test after Task 3 to see how much temperature=0 helped.

Usage:
    python -m benchmark.smoke_test
"""

import json
import os
import sys
import time
from datetime import datetime

# Make repo root importable
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from benchmark.runners.classify_items import classify_items


# 5 deliberately diverse items, no website data — pure model behaviour
SMOKE_ITEMS = [
    {
        "type": "Футболка",
        "brand": "Zara",
        "name_ru": "Футболка хлопок женская Zara",
        "name_en": "T-shirt cotton women",
        "color_size": "Black, M",
    },
    {
        "type": "Часы",
        "brand": "Casio",
        "name_ru": "Часы наручные металлические унисекс Casio",
        "name_en": "Wrist watch metal unisex",
        "color_size": "Silver",
    },
    {
        "type": "Кроссовки",
        "brand": "Nike",
        "name_ru": "Кроссовки текстильные мужские Nike",
        "name_en": "Sneakers textile men",
        "color_size": "White, 42",
    },
    {
        "type": "Куртка",
        "brand": "H&M",
        "name_ru": "Куртка синтетика женская H&M",
        "name_en": "Jacket synthetic women",
        "color_size": "Beige, S",
    },
    {
        "type": "Духи",
        "brand": "Burberry",
        "name_ru": "Парфюмерная вода женская Burberry",
        "name_en": "Eau de parfum women",
        "color_size": "100ml",
    },
]


def main():
    n_runs = 3
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    runs_dir = os.path.join(_REPO_ROOT, "benchmark", "runs")
    os.makedirs(runs_dir, exist_ok=True)

    print(f"[smoke] Running classification {n_runs}x on {len(SMOKE_ITEMS)} items, code_base=eu")
    print(f"[smoke] Timestamp: {timestamp}\n")

    all_runs = []
    for run_idx in range(n_runs):
        print(f"=== Run {run_idx + 1}/{n_runs} ===")
        t0 = time.time()
        try:
            results = classify_items(SMOKE_ITEMS, code_base="eu", verbose=True)
        except Exception as e:
            print(f"[smoke] ERROR in run {run_idx + 1}: {e}")
            results = [{"error": str(e)}] * len(SMOKE_ITEMS)
        elapsed = time.time() - t0
        print(f"[smoke] Run {run_idx + 1} elapsed: {elapsed:.1f}s\n")

        all_runs.append(results)

        out_path = os.path.join(runs_dir, f"smoke_{timestamp}_run{run_idx + 1}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"items": SMOKE_ITEMS, "results": results, "elapsed_seconds": elapsed}, f, ensure_ascii=False, indent=2)
        print(f"[smoke] Saved: {out_path}\n")

        if run_idx < n_runs - 1:
            time.sleep(2)  # mild pause between runs

    # Compare runs
    print("=" * 80)
    print("CONSISTENCY REPORT")
    print("=" * 80)
    print(f"\n{'Item':<50} {'Run1':<12} {'Run2':<12} {'Run3':<12} Same?")
    print("-" * 100)

    n_consistent = 0
    n_total = len(SMOKE_ITEMS)
    for i, item in enumerate(SMOKE_ITEMS):
        codes = []
        for run in all_runs:
            if i < len(run) and "final_code" in run[i]:
                codes.append(run[i]["final_code"] or "<none>")
            else:
                codes.append("<error>")
        all_same = len(set(codes)) == 1
        if all_same and codes[0] not in ("<none>", "<error>"):
            n_consistent += 1

        flag = "OK" if all_same else "DIFF"
        name = item["name_ru"][:48]
        print(f"{name:<50} {codes[0]:<12} {codes[1]:<12} {codes[2]:<12} {flag}")

    consistency_rate = 100.0 * n_consistent / n_total if n_total else 0.0
    print(f"\nConsistency rate: {n_consistent}/{n_total} = {consistency_rate:.1f}%")
    print(f"\nResult files saved in: {runs_dir}/smoke_{timestamp}_run*.json")


if __name__ == "__main__":
    main()
