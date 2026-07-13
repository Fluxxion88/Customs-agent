"""TNVED Classification Agent — main entry point (CLI mode)."""

import math
import sys

import openpyxl

import tnved_db
from column_detector import (
    FIELD_NAME_EN,
    FIELD_NAME_RU,
    FIELD_ORDER_NUM,
    FIELD_PRODUCT_NAME,
    FIELD_URL,
    detect_columns,
    extract_row_dicts,
    extract_urls,
    print_detection_report,
)
from llm_client import LLMClient
from phase1_fetch import run_phase1
from phase2_categorize import run_phase2
from phase3_classify import classify_batch, prepare_batches, prepare_items
from phase4_verify import verify_batch
from phase5_assemble import run_phase5
from config import BATCH_SIZE


def _is_non_empty(value) -> bool:
    if value is None:
        return False
    if isinstance(value, float):
        return not math.isnan(value)
    s = str(value).strip()
    return len(s) > 0


def load_input(path: str) -> tuple[list, list[list]]:
    wb = openpyxl.load_workbook(path)
    ws = wb.worksheets[0]  # Always use first sheet only
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    rows = []
    for r in range(2, ws.max_row + 1):
        row = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
        rows.append(row)
    return headers, rows


def main():
    if len(sys.argv) < 3:
        print("Usage: python main.py <input.xlsx> <output.xlsx>")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    print(f"=== TNVED Classification Agent ===")
    print(f"Input:  {input_path}")
    print(f"Output: {output_path}")
    print()

    tnved_db.check_freshness()

    headers, raw_rows = load_input(input_path)
    total_loaded = len(raw_rows)

    fmt = detect_columns(headers)
    print_detection_report(fmt)

    # Filter phantom rows: remove rows where ALL product fields are empty
    product_fields = [f for f in [FIELD_PRODUCT_NAME, FIELD_NAME_RU, FIELD_NAME_EN] if fmt.has(f)]
    if product_fields:
        def _has_product_data(row):
            return any(_is_non_empty(fmt.extract(row, f)) for f in product_fields)
        raw_rows = [row for row in raw_rows if _has_product_data(row)]
    else:
        for f in [FIELD_URL, FIELD_ORDER_NUM]:
            if fmt.has(f):
                raw_rows = [row for row in raw_rows if _is_non_empty(fmt.extract(row, f))]
                break

    total = len(raw_rows)
    removed = total_loaded - total
    print(f"Loaded {total_loaded} rows, filtered to {total} with product data ({removed} empty rows removed)")
    print()

    row_dicts = extract_row_dicts(raw_rows, fmt)
    urls = extract_urls(raw_rows, fmt)

    # Phase 1
    site_data = run_phase1(urls)
    print()

    # Phase 2
    client = LLMClient()
    categories = run_phase2(row_dicts, site_data, client)
    print()

    # Phase 3+4: Classify + Verify per batch
    items = prepare_items(row_dicts, categories, site_data)
    batches = prepare_batches(items)
    total_batches = len(batches)

    est_minutes = math.ceil(total_batches * 2 * 17 / 60)
    print(f"Phase 3+4: {total_batches} batches, estimated ~{est_minutes} min")

    all_classify = [None] * total
    all_verify = [None] * total

    for batch_idx, batch in enumerate(batches):
        batch_num = batch_idx + 1
        batch_size = len(batch["items"])
        print(f"  Batch {batch_num}/{total_batches} ({batch_size} items)...")

        # Classify
        c_results = classify_batch(client, batch)
        classify_map = {}
        for cr in c_results:
            idx = cr["idx"]
            all_classify[idx] = cr
            classify_map[idx] = cr

        # Verify
        v_results = verify_batch(client, batch, classify_map)
        for vr in v_results:
            all_verify[vr["idx"]] = vr

        verified = sum(1 for vr in v_results if vr["status"] == "VERIFIED")
        conflicts = sum(1 for vr in v_results if vr["status"] == "CONFLICT")
        print(f"    → {verified} verified, {conflicts} conflicts")

    # Fill missing
    for i in range(total):
        if all_classify[i] is None:
            all_classify[i] = {
                "idx": i,
                "code": None,
                "name_ru": row_dicts[i].get("name_ru", ""),
                "confidence": "none",
                "status": "api_error",
                "reasoning": "API unavailable, manual classification required",
            }
        if all_verify[i] is None:
            raw_code = all_classify[i].get("code")
            all_verify[i] = {
                "idx": i,
                "verify_code": "",
                "classify_code": str(raw_code) if raw_code is not None else "",
                "status": "UNVERIFIED",
            }

    phase3_results = all_classify
    phase4_results = all_verify

    ok = sum(1 for r in phase3_results if r.get("status") != "api_error" and r.get("confidence") != "none")
    api_err = sum(1 for r in phase3_results if r.get("status") == "api_error")
    print(f"\nClassified: {ok}/{total}")
    if api_err:
        print(f"API errors: {api_err} items need manual classification")

    verified = sum(1 for r in phase4_results if r["status"] == "VERIFIED")
    conflicts = sum(1 for r in phase4_results if r["status"] == "CONFLICT")
    print(f"Verified: {verified}, Conflicts: {conflicts}")
    print()

    # Phase 5
    run_phase5(output_path, phase3_results, phase4_results, raw_rows, fmt)

    print()
    print("=== Done! ===")


if __name__ == "__main__":
    main()
