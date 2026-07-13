"""Skill: change HS code for a specific row in output xlsx."""

import os
import openpyxl
from openpyxl.styles import PatternFill

from server.followup.skills.col_finder import (
    find_code_column, find_status_column, find_comment_column, get_headers,
)
from server.followup.skills.skill_utils import safe_versioned_copy

GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")


def execute(params: dict, context: dict, output_dir: str) -> dict:
    row_num = params.get("row")
    new_code = str(params.get("new_code", "")).strip()

    if not row_num or not new_code:
        return {"success": False, "error": "Missing row or new_code parameter"}

    output = context.get("output", {})
    current_path = output.get("path", "")

    if not current_path or not os.path.exists(current_path):
        return {"success": False, "error": f"No output file found at: {current_path}"}

    current_version = context.get("current_version", 1)
    new_path, new_filename, new_version = safe_versioned_copy(current_path, output_dir, context, current_version)

    try:
        wb = openpyxl.load_workbook(new_path)
        ws = wb.active

        code_col    = find_code_column(ws)
        status_col  = find_status_column(ws)
        comment_col = find_comment_column(ws)

        if not code_col:
            all_headers = get_headers(ws)
            wb.close()
            os.remove(new_path)
            return {"success": False,
                    "error": f"Could not find HS code column. Available: {list(all_headers.values())}"}

        xlsx_row = int(row_num) + 1  # header is row 1
        if xlsx_row > ws.max_row:
            wb.close()
            os.remove(new_path)
            return {"success": False,
                    "error": f"Row {row_num} exceeds max row {ws.max_row - 1}"}

        old_code = str(ws.cell(xlsx_row, code_col).value or "")
        ws.cell(xlsx_row, code_col).value = new_code

        if status_col:
            ws.cell(xlsx_row, status_col).value = "VERIFIED"
        if comment_col:
            ws.cell(xlsx_row, comment_col).value = f"Code changed manually: {old_code} → {new_code}"

        for col in range(1, ws.max_column + 1):
            ws.cell(xlsx_row, col).fill = GREEN_FILL

        wb.save(new_path)
        wb.close()

        return {
            "success": True,
            "new_file_path": new_path,
            "new_filename": new_filename,
            "new_version": new_version,
            "file_size": os.path.getsize(new_path),
            "changes_summary": f"Row {row_num}: code changed {old_code} → {new_code}",
        }
    except Exception as e:
        if os.path.exists(new_path):
            os.remove(new_path)
        return {"success": False, "error": str(e)}
