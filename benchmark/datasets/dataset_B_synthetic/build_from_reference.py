"""Build Dataset B (synthetic) from Igor's reference code list.

Source: Коды_ТНВЭД_-1.xlsx, sheet 'Лист1', columns B (description) and C (code).
136 rows total. 17 codes are RU-only (not in EU base) — saved separately as
excluded_ru_only.json. The remaining 119 rows form ground_truth.json for EU mode.

Run once:
    python benchmark/datasets/dataset_B_synthetic/build_from_reference.py
"""

import json
import os
import sys

import openpyxl

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_DATASET_DIR = os.path.dirname(os.path.abspath(__file__))

# Path to Igor's reference file. The xlsx is committed at repo root or under data/.
# If it's not in the repo, please place it at one of these paths.
CANDIDATE_SOURCE_PATHS = [
    os.path.join(_REPO_ROOT, "Коды_ТНВЭД_-1.xlsx"),
    os.path.join(_REPO_ROOT, "data", "Коды_ТНВЭД_-1.xlsx"),
    os.path.join(_REPO_ROOT, "examples", "Коды_ТНВЭД_-1.xlsx"),
    # Alternate filename (space instead of underscore)
    os.path.join(_REPO_ROOT, "Коды ТНВЭД -1.xlsx"),
    os.path.join(_REPO_ROOT, "data", "Коды ТНВЭД -1.xlsx"),
    os.path.join(_REPO_ROOT, "examples", "Коды ТНВЭД -1.xlsx"),
    # Downloads fallback (dev machine only)
    os.path.expanduser("~/Downloads/TN-VED/Коды ТНВЭД -1.xlsx"),
    os.path.expanduser("~/Downloads/TN-VED/Коды_ТНВЭД_-1.xlsx"),
]

EU_BASE_PATH = os.path.join(_REPO_ROOT, "data", "tnved_active_eu.json")


def find_source() -> str:
    for p in CANDIDATE_SOURCE_PATHS:
        if os.path.exists(p):
            return p
    raise FileNotFoundError(
        f"Reference file 'Коды_ТНВЭД_-1.xlsx' not found in any of:\n  "
        + "\n  ".join(CANDIDATE_SOURCE_PATHS)
        + "\nPlease place the file there and rerun."
    )


def load_eu_codes() -> set:
    with open(EU_BASE_PATH, "r", encoding="utf-8") as f:
        eu_db = json.load(f)
    codes = set()
    for group in eu_db.get("groups", {}).values():
        for entry in group:
            codes.add(str(entry["code"]))
    return codes


def main():
    source = find_source()
    print(f"Reading reference: {source}")

    wb = openpyxl.load_workbook(source, data_only=True)
    if "Лист1" not in wb.sheetnames:
        raise RuntimeError(f"Sheet 'Лист1' not found in {source}. Available: {wb.sheetnames}")
    ws = wb["Лист1"]

    eu_codes = load_eu_codes()
    print(f"EU base contains {len(eu_codes)} codes")

    included = []
    excluded = []
    skipped_invalid = 0

    for r in range(2, ws.max_row + 1):
        desc = ws.cell(r, 2).value
        code = ws.cell(r, 3).value
        if not desc or not code:
            continue
        desc_str = str(desc).strip()
        # Code is integer in xlsx; convert to 10-digit zero-padded string
        try:
            code_int = int(code)
            code_str = f"{code_int:010d}"
        except (ValueError, TypeError):
            skipped_invalid += 1
            print(f"  WARNING row {r}: invalid code value {code!r}, skipped")
            continue

        if len(code_str) != 10:
            skipped_invalid += 1
            print(f"  WARNING row {r}: code {code_str} not 10 digits, skipped")
            continue

        entry = {
            "id": f"ref_{len(included) + len(excluded) + 1:03d}",
            "name_ru": desc_str,
            "expected_code": code_str,
            "expected_chapter": code_str[:2],
            "expected_heading": code_str[:4],
            "source": "igor_reference_list1",
            "source_row": r,
        }

        if code_str in eu_codes:
            included.append(entry)
        else:
            entry["excluded_reason"] = "ru_only_code_no_eu_equivalent_confirmed"
            excluded.append(entry)

    # Reassign sequential IDs after split (cleaner for inspection)
    for i, e in enumerate(included, start=1):
        e["id"] = f"ref_{i:03d}"
    for i, e in enumerate(excluded, start=1):
        e["id"] = f"excl_{i:03d}"

    print(f"\n  Included (in EU base): {len(included)}")
    print(f"  Excluded (RU-only):    {len(excluded)}")
    print(f"  Skipped (invalid):     {skipped_invalid}")

    # Write ground_truth.json
    gt_path = os.path.join(_DATASET_DIR, "ground_truth.json")
    with open(gt_path, "w", encoding="utf-8") as f:
        json.dump({
            "dataset": "B_synthetic",
            "version": "2026-04-27",
            "code_base": "eu",
            "source": "Коды_ТНВЭД_-1.xlsx :: Лист1",
            "items": included,
        }, f, ensure_ascii=False, indent=2)
    print(f"\nWrote {gt_path}")

    # Write excluded_ru_only.json
    excl_path = os.path.join(_DATASET_DIR, "excluded_ru_only.json")
    with open(excl_path, "w", encoding="utf-8") as f:
        json.dump({
            "dataset": "B_synthetic_excluded",
            "version": "2026-04-27",
            "reason": "These codes exist only in RU base. Awaiting Igor's confirmation of EU equivalents.",
            "items": excluded,
        }, f, ensure_ascii=False, indent=2)
    print(f"Wrote {excl_path}")

    # Quick distribution summary
    from collections import Counter
    chapter_dist = Counter(e["expected_chapter"] for e in included)
    print(f"\nChapter distribution (top 10):")
    for ch, n in chapter_dist.most_common(10):
        print(f"  Chapter {ch}: {n} items")


if __name__ == "__main__":
    main()
