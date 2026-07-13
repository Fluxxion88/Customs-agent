"""Skill: Change HS code for a specific row."""

import re
import os
import shutil
import time
from server.followup.skills.base.skill_base import SkillBase


class ChangeCodeSkill(SkillBase):
    name = "change-code"
    description = "Change HS code for a specific row in the output file"

    def generate_plan(self, message: str, context: dict) -> dict:
        # Try to extract row number and code from message
        row_match = re.search(r'(?:row|строк[уа]?|#)\s*(\d+)', message, re.IGNORECASE)
        code_match = re.search(r'\b(\d{8,10})\b', message)

        row = int(row_match.group(1)) if row_match else None
        code = code_match.group(1) if code_match else None

        steps = []
        if row and code:
            steps.append({
                "action": "change-code",
                "description": f"Change HS code for row {row} to {code}",
                "row": row,
                "code": code,
            })
            steps.append({
                "action": "save",
                "description": "Save new version of the output file",
            })
        else:
            steps.append({
                "action": "change-code",
                "description": f"Change HS code (row and/or code not clearly specified — please confirm)",
                "row": row,
                "code": code,
            })

        return {
            "plan_id": self._new_plan_id(),
            "title": f"Change HS Code{f' (row {row} → {code})' if row and code else ''}",
            "steps": steps,
        }

    def execute(self, params: dict, context: dict) -> dict:
        row = params.get("row")
        code = params.get("code")
        output_path = context.get("output_path")

        if not row or not code:
            return {"success": False, "message": "Row number and new code are required", "data": None}

        if not output_path or not os.path.exists(output_path):
            return {"success": False, "message": "Output file not found", "data": None}

        try:
            import openpyxl
            wb = openpyxl.load_workbook(output_path)
            ws = wb.worksheets[0]

            # Row 1 is header, so data row N = excel row N+1
            excel_row = int(row) + 1
            if excel_row > ws.max_row:
                return {"success": False, "message": f"Row {row} not found in file", "data": None}

            # Find code column (usually column A or B — scan header)
            code_col = None
            for c in range(1, ws.max_column + 1):
                header = str(ws.cell(1, c).value or "").lower()
                if "code" in header or "код" in header or "tnved" in header:
                    code_col = c
                    break

            if not code_col:
                code_col = 1  # fallback to first column

            old_code = ws.cell(excel_row, code_col).value
            ws.cell(excel_row, code_col).value = str(code)

            # Create versioned copy
            base, ext = os.path.splitext(output_path)
            version_path = f"{base}_v{int(time.time())}{ext}"
            shutil.copy2(output_path, version_path)
            wb.save(output_path)
            wb.close()

            return {
                "success": True,
                "message": f"Row {row}: code changed from {old_code} to {code}",
                "data": {"row": row, "old_code": old_code, "new_code": code, "version_path": version_path},
            }

        except Exception as e:
            return {"success": False, "message": f"Error: {e}", "data": None}
