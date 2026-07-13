"""Skill: Force-mark rows as verified (green)."""

import re
import os
from server.followup.skills.base.skill_base import SkillBase


class MarkVerifiedSkill(SkillBase):
    name = "mark-verified"
    description = "Force-mark specific rows as verified (green)"

    def generate_plan(self, message: str, context: dict) -> dict:
        rows = re.findall(r'\b(\d+)\b', message)
        rows = [int(r) for r in rows if 1 <= int(r) <= 10000][:20]

        steps = []
        if rows:
            steps.append({
                "action": "mark-verified",
                "description": f"Mark row(s) {', '.join(str(r) for r in rows)} as VERIFIED (green)",
                "rows": rows,
            })
            steps.append({
                "action": "save",
                "description": "Save updated file",
            })
        else:
            steps.append({
                "action": "mark-verified",
                "description": "Mark specified rows as VERIFIED — please provide row numbers",
                "rows": [],
            })

        return {
            "plan_id": self._new_plan_id(),
            "title": f"Mark Verified: row(s) {rows if rows else '(specify)'}",
            "steps": steps,
        }

    def execute(self, params: dict, context: dict) -> dict:
        rows = params.get("rows", [])
        output_path = context.get("output_path")

        if not rows:
            return {"success": False, "message": "No rows specified", "data": None}

        if not output_path or not os.path.exists(output_path):
            return {"success": False, "message": "Output file not found", "data": None}

        try:
            import openpyxl
            from openpyxl.styles import PatternFill

            wb = openpyxl.load_workbook(output_path)
            ws = wb.worksheets[0]
            green_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
            updated = []

            for row in rows:
                excel_row = int(row) + 1
                if excel_row <= ws.max_row:
                    for col in range(1, ws.max_column + 1):
                        ws.cell(excel_row, col).fill = green_fill
                    updated.append(row)

            wb.save(output_path)
            wb.close()

            return {
                "success": True,
                "message": f"Marked {len(updated)} row(s) as verified: {updated}",
                "data": {"rows_updated": updated},
            }
        except Exception as e:
            return {"success": False, "message": f"Error: {e}", "data": None}
