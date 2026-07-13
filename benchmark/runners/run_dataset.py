"""Run a synthetic dataset through the classification pipeline.

Reads ground_truth.json from a dataset folder, runs classification (Phase 2 + 3 + 4 + 4.5),
saves raw results with expected_code attached for later evaluation.

Usage:
    python -m benchmark.runners.run_dataset --dataset B --code-base eu

Output: benchmark/runs/<dataset>_<code_base>_<timestamp>.json
"""

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime

# Make repo root importable
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from benchmark.runners.classify_items import classify_items


DATASET_PATHS = {
    "B": os.path.join(_REPO_ROOT, "benchmark", "datasets", "dataset_B_synthetic"),
}


def load_dataset(name: str) -> dict:
    """Load a dataset's ground_truth.json."""
    if name not in DATASET_PATHS:
        raise ValueError(f"Unknown dataset {name!r}. Available: {list(DATASET_PATHS)}")
    path = os.path.join(DATASET_PATHS[name], "ground_truth.json")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Ground truth not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def items_to_row_dicts(items: list[dict]) -> list[dict]:
    """Convert ground-truth items to row_dicts expected by classify_items.

    Synthetic items have only name_ru. type/brand/name_en/color_size left empty.
    """
    return [
        {
            "type": "",
            "brand": "",
            "name_ru": item["name_ru"],
            "name_en": "",
            "color_size": "",
        }
        for item in items
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, choices=list(DATASET_PATHS.keys()))
    ap.add_argument("--code-base", default="eu", choices=["eu", "ru"])
    ap.add_argument("--limit", type=int, default=0,
                    help="Process only first N items (0 = all). For quick testing.")
    args = ap.parse_args()

    print(f"[runner] Loading Dataset {args.dataset}...")
    ds = load_dataset(args.dataset)
    items = ds["items"]
    if args.limit > 0:
        items = items[:args.limit]
        print(f"[runner] Limit: processing first {len(items)} items only")

    print(f"[runner] {len(items)} items, code_base={args.code_base}")
    print(f"[runner] Source: {ds.get('source', '<unknown>')}")
    print()

    row_dicts = items_to_row_dicts(items)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    runs_dir = os.path.join(_REPO_ROOT, "benchmark", "runs")
    os.makedirs(runs_dir, exist_ok=True)
    out_filename = f"dataset_{args.dataset}_{args.code_base}_{timestamp}.json"
    out_path = os.path.join(runs_dir, out_filename)

    t0 = time.time()
    error = None
    classification_results = []
    try:
        classification_results = classify_items(row_dicts, code_base=args.code_base, verbose=True)
    except KeyboardInterrupt:
        print("\n[runner] Interrupted by user")
        error = "interrupted"
    except Exception as e:
        print(f"\n[runner] FATAL: {type(e).__name__}: {e}")
        traceback.print_exc()
        error = f"{type(e).__name__}: {e}"

    elapsed = time.time() - t0
    print(f"\n[runner] Total elapsed: {elapsed:.1f}s")

    # Combine ground truth with results — even on partial failure
    combined = []
    for i, gt_item in enumerate(items):
        if i < len(classification_results):
            res = classification_results[i]
        else:
            # Item never reached — runner crashed before processing it
            res = {
                "idx": i,
                "classifier_code": "",
                "verifier_code": "",
                "arbiter_code": "",
                "final_code": "",
                "status": "runner_crashed",
                "classifier_reasoning": "",
                "verifier_reasoning": "",
                "arbiter_reasoning": "",
                "top3_groups": [],
            }
        combined.append({
            "id": gt_item["id"],
            "name_ru": gt_item["name_ru"],
            "expected_code": gt_item["expected_code"],
            "expected_chapter": gt_item.get("expected_chapter", gt_item["expected_code"][:2]),
            "expected_heading": gt_item.get("expected_heading", gt_item["expected_code"][:4]),
            **res,
        })

    output = {
        "run_metadata": {
            "dataset": args.dataset,
            "code_base": args.code_base,
            "timestamp": timestamp,
            "elapsed_seconds": round(elapsed, 1),
            "items_total": len(items),
            "items_processed": len(classification_results),
            "error": error,
        },
        "results": combined,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"[runner] Saved: {out_path}")
    if error:
        print(f"[runner] ⚠️  Run completed WITH ERRORS. Processed {len(classification_results)}/{len(items)} items.")
        sys.exit(1)


if __name__ == "__main__":
    main()
