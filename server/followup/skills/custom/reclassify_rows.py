"""Skill: Reclassify specific rows with additional context."""

import re
from server.followup.skills.base.skill_base import SkillBase


class ReclassifyRowsSkill(SkillBase):
    name = "reclassify-rows"
    description = "Reclassify specific rows with additional context"

    def generate_plan(self, message: str, context: dict) -> dict:
        # Extract row numbers
        rows = re.findall(r'\b(\d+)\b', message)
        rows = [int(r) for r in rows if 1 <= int(r) <= 10000][:10]  # cap at 10

        steps = []
        if rows:
            steps.append({
                "action": "reclassify",
                "description": f"Reclassify row(s): {', '.join(str(r) for r in rows)} with additional context",
                "rows": rows,
            })
        else:
            steps.append({
                "action": "reclassify",
                "description": "Reclassify flagged rows (requires row numbers to be specified)",
                "rows": [],
            })

        steps.append({
            "action": "update",
            "description": "Update output file with new classification results",
        })

        return {
            "plan_id": self._new_plan_id(),
            "title": f"Reclassify Row(s): {rows if rows else '(specify rows)'}",
            "steps": steps,
        }

    def execute(self, params: dict, context: dict) -> dict:
        rows = params.get("rows", [])
        extra_context = params.get("context", "")

        if not rows:
            return {
                "success": False,
                "message": "No rows specified for reclassification",
                "data": None,
            }

        # Stub — in production this would call the LLM pipeline for specific rows
        return {
            "success": True,
            "message": (
                f"Reclassification queued for row(s): {', '.join(str(r) for r in rows)}. "
                f"Full reclassification requires re-running the pipeline."
            ),
            "data": {"rows": rows, "extra_context": extra_context},
        }
