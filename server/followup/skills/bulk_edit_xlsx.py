"""Skill: Universal bulk editor for the output xlsx file.

Supported operations:
  set_code           — set HS code for specific rows (or all_flagged / all)
  set_all_in_column  — overwrite EVERY data cell in a column with a value
  set_cell           — set any cell value by column name
  replace_in_column  — find & replace in a column
  delete_rows        — delete specific rows
  mark_verified      — set status=VERIFIED + green fill
  mark_flagged       — set status=CONFLICT + yellow fill
"""

import os
import re
import openpyxl
from openpyxl.styles import PatternFill

from server.followup.skills.col_finder import (
    find_column, find_code_column, find_status_column,
    find_comment_column, get_headers,
)
from server.followup.skills.skill_utils import safe_versioned_copy

GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
YELLOW_FILL = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")


def _resolve_rows(ws, rows_param, status_col) -> list:
    """
    Resolve rows_param to xlsx row indices (1-based, header = row 1).

    Accepts:
      - list of ints (1-based data rows, e.g. [1, 3, 7])
      - "all"           — every data row
      - "all_flagged"   — rows with CONFLICT/FLAGGED/UNVERIFIED status
      - "all_verified"  — rows with VERIFIED status
      - "range:1-5"     — data rows 1 through 5 inclusive
    """
    if rows_param == "all":
        return list(range(2, ws.max_row + 1))

    if rows_param == "all_flagged":
        if not status_col:
            return []
        return [
            r for r in range(2, ws.max_row + 1)
            if str(ws.cell(r, status_col).value or "").upper()
            in ("CONFLICT", "FLAGGED", "UNVERIFIED")
        ]

    if rows_param == "all_verified":
        if not status_col:
            return []
        return [
            r for r in range(2, ws.max_row + 1)
            if str(ws.cell(r, status_col).value or "").upper() == "VERIFIED"
        ]

    if isinstance(rows_param, str) and rows_param.startswith("range:"):
        m = re.match(r'range:(\d+)-(\d+)', rows_param)
        if m:
            start, end = int(m.group(1)), int(m.group(2))
            return [r + 1 for r in range(start, end + 1)]
        return []

    if isinstance(rows_param, list):
        return [int(r) + 1 for r in rows_param if str(r).isdigit() or isinstance(r, int)]

    return []




def _fail(wb, new_path: str, msg: str) -> dict:
    wb.close()
    if os.path.exists(new_path):
        try:
            os.remove(new_path)
        except OSError:
            pass
    return {"success": False, "error": msg}


def execute(params: dict, context: dict, output_dir: str) -> dict:
    operation = params.get("operation", "set_code")
    output = context.get("output", {})
    current_path = output.get("path", "")
    current_version = context.get("current_version", 1)

    if not current_path or not os.path.exists(current_path):
        return {"success": False, "error": f"No output file found: {current_path}"}

    new_path, new_filename, new_version = safe_versioned_copy(current_path, output_dir, context, current_version)

    try:
        wb = openpyxl.load_workbook(new_path)
        ws = wb.active

        code_col   = find_code_column(ws)
        status_col = find_status_column(ws)
        comment_col = find_comment_column(ws)
        all_headers = get_headers(ws)

        changes_summary = ""

        # ── set_code ──────────────────────────────────────────────────────────
        if operation == "set_code":
            value = str(params.get("value", "")).strip()
            rows_param = params.get("rows", [])

            if not value:
                return _fail(wb, new_path, "Missing 'value' (new HS code)")
            if not code_col:
                return _fail(wb, new_path,
                    f"Could not find HS code column. Available columns: {list(all_headers.values())}")

            # find_row_by: search for a row by value in a given column
            if "find_row_by" in params:
                search_col_name = str(params["find_row_by"].get("column", "")).strip()
                search_value = str(params["find_row_by"].get("value", "")).strip()
                search_col = find_column(ws, search_col_name) if search_col_name else None
                if not search_col:
                    return _fail(wb, new_path,
                        f"find_row_by: column '{search_col_name}' not found. Available: {list(all_headers.values())}")
                target_rows = []
                for r in range(2, ws.max_row + 1):
                    cell_val = str(ws.cell(r, search_col).value or "").strip()
                    if cell_val == search_value:
                        target_rows = [r]
                        break
                if not target_rows:
                    return _fail(wb, new_path,
                        f"find_row_by: no row found where '{search_col_name}' = '{search_value}'")
            else:
                target_rows = _resolve_rows(ws, rows_param, status_col)
                if not target_rows:
                    return _fail(wb, new_path, f"No matching rows for: {rows_param}")

            changed = 0
            for xlsx_row in target_rows:
                if xlsx_row > ws.max_row:
                    continue
                old_code = str(ws.cell(xlsx_row, code_col).value or "")
                ws.cell(xlsx_row, code_col).value = value
                if status_col:
                    ws.cell(xlsx_row, status_col).value = "VERIFIED"
                if comment_col:
                    ws.cell(xlsx_row, comment_col).value = f"Code changed manually: {old_code} → {value}"
                for col in range(1, ws.max_column + 1):
                    ws.cell(xlsx_row, col).fill = GREEN_FILL
                changed += 1

            rows_label = rows_param if isinstance(rows_param, str) else str([r - 1 for r in target_rows])
            changes_summary = f"Code set to {value} for {changed} row(s) [{rows_label}]"

        # ── set_all_in_column ─────────────────────────────────────────────────
        # Sets EVERY data row in a column to the given value.
        # Also triggered when replace_in_column has wildcard find ("*", ".*", "all", "")
        elif operation == "set_all_in_column" or (
            operation == "replace_in_column"
            and str(params.get("find", "")).strip() in ("*", ".*", "all", "")
        ):
            col_name = str(params.get("column", "")).strip()
            value = str(params.get("value", params.get("replace", ""))).strip()

            if not col_name:
                return _fail(wb, new_path, "Missing 'column' parameter")

            target_col = find_column(ws, col_name)
            if not target_col:
                return _fail(wb, new_path,
                    f"Column '{col_name}' not found. Available: {list(all_headers.values())}")

            changed = 0
            for r in range(2, ws.max_row + 1):
                if ws.cell(r, target_col).value is not None or True:  # set even empty cells
                    ws.cell(r, target_col).value = value
                    changed += 1

            col_header = all_headers.get(target_col, col_name)
            changes_summary = (
                f"Column '{col_header}' — all {changed} row(s) set to '{value}'"
            )

        # ── set_cell ──────────────────────────────────────────────────────────
        elif operation == "set_cell":
            rows_param = params.get("rows", [])
            col_name = str(params.get("column", "")).strip()
            value = str(params.get("value", ""))

            if not col_name:
                return _fail(wb, new_path, "Missing 'column' parameter")

            target_col = find_column(ws, col_name)
            if not target_col:
                return _fail(wb, new_path,
                    f"Column '{col_name}' not found. Available: {list(all_headers.values())}")

            if "find_row_by" in params:
                search_col_name = str(params["find_row_by"].get("column", "")).strip()
                search_value = str(params["find_row_by"].get("value", "")).strip()
                search_col = find_column(ws, search_col_name) if search_col_name else None
                if not search_col:
                    return _fail(wb, new_path,
                        f"find_row_by: column '{search_col_name}' not found. Available: {list(all_headers.values())}")
                target_rows = []
                for r in range(2, ws.max_row + 1):
                    cell_val = str(ws.cell(r, search_col).value or "").strip()
                    if cell_val == search_value:
                        target_rows = [r]
                        break
                if not target_rows:
                    return _fail(wb, new_path,
                        f"find_row_by: no row found where '{search_col_name}' = '{search_value}'")
            else:
                target_rows = _resolve_rows(ws, rows_param, status_col)
                if not target_rows:
                    return _fail(wb, new_path, f"No matching rows for: {rows_param}")

            changed = 0
            for xlsx_row in target_rows:
                if xlsx_row > ws.max_row:
                    continue
                ws.cell(xlsx_row, target_col).value = value
                changed += 1

            col_header = all_headers.get(target_col, col_name)
            rows_label = rows_param if isinstance(rows_param, str) else str([r - 1 for r in target_rows])
            changes_summary = f"Column '{col_header}' set to '{value}' for {changed} row(s) [{rows_label}]"

        # ── replace_in_column ─────────────────────────────────────────────────
        elif operation == "replace_in_column":
            col_name = str(params.get("column", "")).strip()
            find_val = str(params.get("find", "")).strip()
            replace_val = str(params.get("replace", "")).strip()

            if not col_name or not find_val:
                return _fail(wb, new_path, "Missing 'column' or 'find' parameter")

            target_col = find_column(ws, col_name)
            if not target_col:
                return _fail(wb, new_path,
                    f"Column '{col_name}' not found. Available: {list(all_headers.values())}")

            changed = 0
            for r in range(2, ws.max_row + 1):
                cell_val = str(ws.cell(r, target_col).value or "").strip()
                if cell_val == find_val:
                    ws.cell(r, target_col).value = replace_val
                    changed += 1

            if changed == 0:
                return _fail(wb, new_path,
                    f"No cells with value '{find_val}' found in column '{col_name}'")

            col_header = all_headers.get(target_col, col_name)
            changes_summary = (
                f"Replaced '{find_val}' → '{replace_val}' in column "
                f"'{col_header}': {changed} cell(s) changed"
            )

        # ── delete_rows ───────────────────────────────────────────────────────
        elif operation == "delete_rows":
            rows_param = params.get("rows", [])
            target_rows = _resolve_rows(ws, rows_param, status_col)
            if not target_rows:
                return _fail(wb, new_path, "No rows specified for deletion")

            for xlsx_row in sorted(target_rows, reverse=True):
                if xlsx_row <= ws.max_row:
                    ws.delete_rows(xlsx_row)

            data_rows_deleted = sorted([r - 1 for r in target_rows])
            changes_summary = f"Deleted {len(target_rows)} row(s): {data_rows_deleted}"

        # ── mark_verified ─────────────────────────────────────────────────────
        elif operation == "mark_verified":
            rows_param = params.get("rows", [])
            target_rows = _resolve_rows(ws, rows_param, status_col)
            if not target_rows:
                return _fail(wb, new_path, f"No matching rows for: {rows_param}")

            changed = 0
            for xlsx_row in target_rows:
                if xlsx_row > ws.max_row:
                    continue
                if status_col:
                    ws.cell(xlsx_row, status_col).value = "VERIFIED"
                for col in range(1, ws.max_column + 1):
                    ws.cell(xlsx_row, col).fill = GREEN_FILL
                changed += 1

            rows_label = rows_param if isinstance(rows_param, str) else str([r - 1 for r in target_rows])
            changes_summary = f"Marked {changed} row(s) as VERIFIED (green) [{rows_label}]"

        # ── mark_flagged ──────────────────────────────────────────────────────
        elif operation == "mark_flagged":
            rows_param = params.get("rows", [])
            target_rows = _resolve_rows(ws, rows_param, status_col)
            if not target_rows:
                return _fail(wb, new_path, f"No matching rows for: {rows_param}")

            changed = 0
            for xlsx_row in target_rows:
                if xlsx_row > ws.max_row:
                    continue
                if status_col:
                    ws.cell(xlsx_row, status_col).value = "CONFLICT"
                for col in range(1, ws.max_column + 1):
                    ws.cell(xlsx_row, col).fill = YELLOW_FILL
                changed += 1

            rows_label = rows_param if isinstance(rows_param, str) else str([r - 1 for r in target_rows])
            changes_summary = f"Marked {changed} row(s) as CONFLICT/yellow [{rows_label}]"

        else:
            return _fail(wb, new_path, f"Unknown operation: '{operation}'")

        wb.save(new_path)
        wb.close()

        print(f"[SKILL] Saved v{new_version}: {new_path} | exists: {os.path.exists(new_path)}")
        # Verify original is untouched (path must differ)
        ctx_output_path = context.get("output", {}).get("path", "")
        if ctx_output_path:
            print(f"[SKILL] Original still exists: {os.path.exists(ctx_output_path)} | path: {ctx_output_path}")

        return {
            "success": True,
            "new_file_path": new_path,
            "new_filename": new_filename,
            "new_version": new_version,
            "file_size": os.path.getsize(new_path),
            "changes_summary": changes_summary,
        }

    except Exception as e:
        if os.path.exists(new_path):
            try:
                os.remove(new_path)
            except OSError:
                pass
        return {"success": False, "error": str(e)}
