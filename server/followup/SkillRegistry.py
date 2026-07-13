"""Skill registry for the Follow-Up Agent."""

import re
from typing import Optional


SKILL_TRIGGERS: dict[str, list[str]] = {
    "change-code": [
        "измени код", "change code", "поменяй код", "set code", "обнови код",
        "update code", "изменить код",
    ],
    "reclassify-rows": [
        "переклассифицируй", "reclassify", "пересчитай", "re-classify",
        "reclassify rows", "классифицируй заново",
    ],
    "mark-verified": [
        "подтверди", "mark verified", "mark green", "подтвердить",
        "сделай зеленым", "mark as verified",
    ],
    "mark-flagged": [
        "пометь", "mark flagged", "mark yellow", "отметить",
        "сделай желтым", "mark as flagged", "требует проверки",
    ],
    "bulk-edit-xlsx": [
        "измени код строки", "замени все", "удали строку", "удалить строку",
        "удали строки", "удалить строки", "убери строки", "убери строку",
        "delete row", "delete rows", "replace all", "массовая замена", "bulk edit",
        "массовое изменение", "подтверди все", "пометь жёлтым", "mark all",
        "confirm all", "flag all", "все жёлтые", "all flagged",
    ],
}


class SkillRegistry:
    """Registry for Follow-Up Agent skills."""

    def __init__(self):
        self._skills = {}
        self._load_default_skills()

    def _load_default_skills(self):
        """Register built-in skill handlers."""
        from server.followup.skills.custom.change_code import ChangeCodeSkill
        from server.followup.skills.custom.reclassify_rows import ReclassifyRowsSkill
        from server.followup.skills.custom.mark_verified import MarkVerifiedSkill
        from server.followup.skills.custom.mark_flagged import MarkFlaggedSkill

        self._skills["change-code"] = ChangeCodeSkill()
        self._skills["reclassify-rows"] = ReclassifyRowsSkill()
        self._skills["mark-verified"] = MarkVerifiedSkill()
        self._skills["mark-flagged"] = MarkFlaggedSkill()

    def detect_skill(self, message: str) -> Optional[str]:
        """
        Detect which skill (if any) should handle this message.
        Returns skill name or None.
        """
        msg_lower = message.lower()
        for skill_name, triggers in SKILL_TRIGGERS.items():
            for trigger in triggers:
                if trigger in msg_lower:
                    return skill_name
        return None

    def get_skill(self, name: str):
        """Get a skill by name."""
        return self._skills.get(name)

    def list_skills(self) -> list[str]:
        """Return all registered skill names."""
        return list(self._skills.keys())

    def execute(self, skill_name: str, params: dict, context: dict) -> dict:
        """Execute a skill with given parameters and context."""
        skill = self.get_skill(skill_name)
        if not skill:
            return {"success": False, "error": f"Skill '{skill_name}' not found"}
        try:
            return skill.execute(params, context)
        except Exception as e:
            return {"success": False, "error": str(e)}

    def generate_plan(self, skill_name: str, message: str, context: dict) -> dict:
        """Generate a plan for the given skill based on user message."""
        skill = self.get_skill(skill_name)
        if not skill:
            return {}
        try:
            return skill.generate_plan(message, context)
        except Exception as e:
            return {"success": False, "error": str(e)}
