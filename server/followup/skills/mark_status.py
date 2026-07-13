"""Skill: mark rows as verified (green) or flagged (yellow)."""

import os
import openpyxl
from openpyxl.styles import PatternFill

from server.followup.skills.col_finder import find_status_column
from server.followup.skills.skill_utils import safe_versioned_copy

GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
YELLOW_FILL = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")


def execute(params: dict, context: dict, output_dir: str, mark_as: str = "verified") -> dict:
    rows_param = params.get("rows", [])

    output = context.get("output", {})
    current_path = output.get("path", "")

    if not current_path or not os.path.exists(current_path):
        return {"success": False, "error": f"No output file found: {current_path}"}

    current_version = context.get("current_version", 1)
    new_path, new_filename, new_version = safe_versioned_copy(current_path, output_dir, context, current_version)

    try:
        wb = openpyxl.load_workbook(new_path)
        ws = wb.active

        status_col = find_status_column(ws)

        fill = GREEN_FILL if mark_as == "verified" else YELLOW_FILL
        new_status = "VERIFIED" if mark_as == "verified" else "CONFLICT"

        target_rows: list[int] = []

        if rows_param == "all_flagged":
            if status_col:
                for r in range(2, ws.max_row + 1):
                    val = str(ws.cell(r, status_col).value or "").upper()
                    if val in ("CONFLICT", "FLAGGED", "UNVERIFIED"):
                        target_rows.append(r)
        elif rows_param == "all_verified":
            if status_col:
                for r in range(2, ws.max_row + 1):
                    val = str(ws.cell(r, status_col).value or "").upper()
                    if val == "VERIFIED":
                        target_rows.append(r)
        elif rows_param == "all":
            target_rows = list(range(2, ws.max_row + 1))
        elif isinstance(rows_param, list):
            target_rows = [int(r) + 1 for r in rows_param
                           if str(r).isdigit() or isinstance(r, int)]

        if not target_rows:
            wb.close()
            os.remove(new_path)
            return {"success": False, "error": "No matching rows to update"}

        changed = 0
        for xlsx_row in target_rows:
            if xlsx_row > ws.max_row:
                continue
            if status_col:
                ws.cell(xlsx_row, status_col).value = new_status
            for col in range(1, ws.max_column + 1):
                ws.cell(xlsx_row, col).fill = fill
            changed += 1

        wb.save(new_path)
        wb.close()

        return {
            "success": True,
            "new_file_path": new_path,
            "new_filename": new_filename,
            "new_version": new_version,
            "file_size": os.path.getsize(new_path),
            "changes_summary": f"Marked {changed} rows as {mark_as}",
        }
    except Exception as e:
        if os.path.exists(new_path):
            os.remove(new_path)
        return {"success": False, "error": str(e)}
