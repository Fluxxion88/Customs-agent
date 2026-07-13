"""Skill: edit a specific cell value."""

import os
import openpyxl

from server.followup.skills.col_finder import find_column, get_headers
from server.followup.skills.skill_utils import safe_versioned_copy


def execute(params: dict, context: dict, output_dir: str) -> dict:
    row_num = params.get("row")
    col_name = str(params.get("col", "")).strip()
    new_value = str(params.get("value", ""))

    if not row_num or not col_name:
        return {"success": False, "error": "Missing row or col parameter"}

    output = context.get("output", {})
    current_path = output.get("path", "")

    if not current_path or not os.path.exists(current_path):
        return {"success": False, "error": f"No output file: {current_path}"}

    current_version = context.get("current_version", 1)
    new_path, new_filename, new_version = safe_versioned_copy(current_path, output_dir, context, current_version)

    try:
        wb = openpyxl.load_workbook(new_path)
        ws = wb.active

        target_col = find_column(ws, col_name)
        if not target_col:
            all_headers = get_headers(ws)
            wb.close()
            os.remove(new_path)
            return {"success": False,
                    "error": f"Column '{col_name}' not found. Available: {list(all_headers.values())}"}

        xlsx_row = int(row_num) + 1
        if xlsx_row > ws.max_row:
            wb.close()
            os.remove(new_path)
            return {"success": False, "error": f"Row {row_num} exceeds max"}

        old_value = str(ws.cell(xlsx_row, target_col).value or "")
        ws.cell(xlsx_row, target_col).value = new_value

        wb.save(new_path)
        wb.close()

        return {
            "success": True,
            "new_file_path": new_path,
            "new_filename": new_filename,
            "new_version": new_version,
            "file_size": os.path.getsize(new_path),
            "changes_summary": f"Row {row_num}, col '{col_name}': '{old_value}' → '{new_value}'",
        }
    except Exception as e:
        if os.path.exists(new_path):
            os.remove(new_path)
        return {"success": False, "error": str(e)}
