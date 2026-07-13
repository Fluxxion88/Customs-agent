"""Build Dataset A (real reestrs) from Igor's corrected xlsx files.

Reads 5 corrected files, extracts (name, code) pairs from columns 20 and 21,
filters out invalid rows (empty code, malformed code, RU-only codes for EU mode).
Outputs ground_truth.json for benchmarking.

Run once:
    python benchmark/datasets/dataset_A_real/build_from_corrected.py
"""

import json
import os
import sys
from collections import Counter

import openpyxl

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_DATASET_DIR = os.path.dirname(os.path.abspath(__file__))
_SOURCE_DIR = os.path.join(_DATASET_DIR, "source_files")

EU_BASE_PATH = os.path.join(_REPO_ROOT, "data", "tnved_active_eu.json")

# Files placed in source_files/ with short clean names.
SOURCE_FILES = [
    {"filename": "0415.xlsx",         "label": "0415",         "format": "reestr"},
    {"filename": "Belostok.xlsx",     "label": "Belostok",     "format": "reestr"},
    {"filename": "pal_92.xlsx",       "label": "pal_92",       "format": "reestr"},
    {"filename": "report_1504.xlsx",  "label": "report_1504",  "format": "pivot"},
    {"filename": "SH_MUC1.xlsx",      "label": "SH_MUC1",      "format": "reestr"},
]

# Standard reestr format columns (1-based openpyxl)
COL_NAME = 20   # "Наименование товара"
COL_CODE = 21   # "Код ТН ВЭД"
COL_URL  = 19   # "Ссылка на товар" (kept for future A2 mode)

# Pivot format (report_1504): 2-column pivot table
# col1 = product name OR group header (10-digit code), col2 = code OR aggregate value
# Group header rows (col1 looks like a 10-digit code) are skipped.
PIVOT_COL_NAME = 1
PIVOT_COL_CODE = 2


def load_eu_codes() -> set:
    with open(EU_BASE_PATH, "r", encoding="utf-8") as f:
        eu_db = json.load(f)
    codes = set()
    for group in eu_db.get("groups", {}).values():
        for entry in group:
            codes.add(str(entry["code"]))
    return codes


def normalize_code(val) -> str:
    """Convert code value to 10-digit string. Returns '' on failure."""
    if val is None or str(val).strip() == "":
        return ""
    try:
        n = int(float(val))
        s = f"{n:010d}"
        return s if len(s) == 10 else ""
    except (ValueError, TypeError):
        return ""


def _is_code_like(val) -> bool:
    """Return True if val looks like a 10-digit HS code (group header row in pivot)."""
    if val is None:
        return False
    s = str(val).strip()
    return len(s) == 10 and s.isdigit()


def process_file(file_meta: dict, eu_codes: set, item_id_start: int) -> tuple:
    """Process one xlsx file. Returns (included_items, excluded_items, stats)."""
    path = os.path.join(_SOURCE_DIR, file_meta["filename"])
    if not os.path.exists(path):
        raise FileNotFoundError(f"Source file not found: {path}")

    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    fmt = file_meta.get("format", "reestr")

    included = []
    excluded = []
    stats = {
        "rows_total": 0,
        "rows_no_name": 0,
        "rows_no_code": 0,
        "rows_invalid_code": 0,
        "rows_ru_only": 0,
        "rows_included": 0,
    }

    # Pivot format: start at row 4 (row 3 is header, row 4 starts data)
    start_row = 4 if fmt == "pivot" else 2

    next_id = item_id_start
    for r in range(start_row, ws.max_row + 1):
        stats["rows_total"] += 1

        if fmt == "pivot":
            col1 = ws.cell(r, PIVOT_COL_NAME).value
            col2 = ws.cell(r, PIVOT_COL_CODE).value
            # Skip group header rows (col1 is a 10-digit code)
            if _is_code_like(col1):
                stats["rows_total"] -= 1  # don't count as data row
                continue
            name = col1
            code_raw = col2
            url = None
        else:
            name = ws.cell(r, COL_NAME).value
            code_raw = ws.cell(r, COL_CODE).value
            url = ws.cell(r, COL_URL).value

        name_str = str(name).strip() if name else ""
        if not name_str:
            stats["rows_no_name"] += 1
            continue

        code_str = normalize_code(code_raw)
        if not code_str:
            if not code_raw or str(code_raw).strip() == "":
                stats["rows_no_code"] += 1
            else:
                stats["rows_invalid_code"] += 1
            continue

        record = {
            "id": f"a_{next_id:05d}",
            "name_ru": name_str,
            "expected_code": code_str,
            "expected_chapter": code_str[:2],
            "expected_heading": code_str[:4],
            "url": str(url).strip() if url else "",
            "source_file": file_meta["label"],
            "source_row": r,
        }
        next_id += 1

        if code_str in eu_codes:
            included.append(record)
            stats["rows_included"] += 1
        else:
            record["excluded_reason"] = "ru_only_code_no_eu_equivalent_confirmed"
            excluded.append(record)
            stats["rows_ru_only"] += 1

    wb.close()
    return included, excluded, stats


def main():
    if not os.path.isdir(_SOURCE_DIR):
        print(f"ERROR: Source directory does not exist:")
        print(f"  {_SOURCE_DIR}")
        print()
        print(f"Please create it and place the 5 xlsx files there:")
        for f in SOURCE_FILES:
            print(f"  - {f['filename']}")
        sys.exit(1)

    missing = [f["filename"] for f in SOURCE_FILES
               if not os.path.exists(os.path.join(_SOURCE_DIR, f["filename"]))]
    if missing:
        print(f"ERROR: missing source files in {_SOURCE_DIR}:")
        for m in missing:
            print(f"  - {m}")
        sys.exit(1)

    eu_codes = load_eu_codes()
    print(f"EU base contains {len(eu_codes)} codes")
    print()

    all_included = []
    all_excluded = []
    all_stats = {}
    next_id = 1

    for f in SOURCE_FILES:
        print(f"Processing: {f['filename']}")
        inc, exc, stats = process_file(f, eu_codes, next_id)
        all_stats[f["label"]] = stats
        all_included.extend(inc)
        all_excluded.extend(exc)
        next_id += len(inc) + len(exc)
        print(f"  total rows: {stats['rows_total']}, included: {stats['rows_included']}, "
              f"excluded ru-only: {stats['rows_ru_only']}, "
              f"skipped no_name: {stats['rows_no_name']}, "
              f"no_code: {stats['rows_no_code']}, "
              f"invalid_code: {stats['rows_invalid_code']}")

    print()
    print(f"=== TOTALS ===")
    print(f"  Included (in EU base): {len(all_included)}")
    print(f"  Excluded (RU-only):    {len(all_excluded)}")
    print()

    chapter_dist = Counter(r["expected_chapter"] for r in all_included)
    print(f"Chapter distribution (top 15):")
    for ch, n in chapter_dist.most_common(15):
        pct = 100.0 * n / len(all_included) if all_included else 0
        print(f"  Chapter {ch}: {n:>4} ({pct:.1f}%)")
    print()

    source_dist = Counter(r["source_file"] for r in all_included)
    print(f"Source file distribution:")
    for src, n in source_dist.most_common():
        print(f"  {src}: {n}")
    print()

    gt_path = os.path.join(_DATASET_DIR, "ground_truth.json")
    with open(gt_path, "w", encoding="utf-8") as f:
        json.dump({
            "dataset": "A_real",
            "version": "2026-04-27",
            "code_base": "eu",
            "source": "5 corrected reestrs from Igor (Belostok, pal_92, SH_MUC1, 0415, report_1504)",
            "build_stats": all_stats,
            "items": all_included,
        }, f, ensure_ascii=False, indent=2)
    print(f"Wrote {gt_path}")

    excl_path = os.path.join(_DATASET_DIR, "excluded_ru_only.json")
    with open(excl_path, "w", encoding="utf-8") as f:
        json.dump({
            "dataset": "A_real_excluded",
            "version": "2026-04-27",
            "reason": "These items use RU-only codes (no EU equivalent confirmed). Pending Igor's clarification.",
            "items": all_excluded,
        }, f, ensure_ascii=False, indent=2)
    print(f"Wrote {excl_path}")


if __name__ == "__main__":
    main()
