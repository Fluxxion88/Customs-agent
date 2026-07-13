"""Base class for Follow-Up Agent skills."""

import uuid
from abc import ABC, abstractmethod
from typing import Any


class SkillBase(ABC):
    """Abstract base for all Follow-Up skills."""

    name: str = "base"
    description: str = ""

    @abstractmethod
    def execute(self, params: dict, context: dict) -> dict:
        """
        Execute the skill.

        Args:
            params: Skill-specific parameters (parsed from user message or plan)
            context: Session context dict (task_id, output_path, etc.)

        Returns:
            dict with at least:
                - success: bool
                - message: str (human-readable result)
                - data: any (optional result data)
        """
        ...

    def generate_plan(self, message: str, context: dict) -> dict:
        """
        Generate a plan dict from the user's message.
        Override in subclasses for custom plan generation.

        Returns:
            dict with:
                - plan_id: str
                - title: str
                - steps: list of {action, description}
        """
        return {
            "plan_id": str(uuid.uuid4()),
            "title": f"Execute {self.name}",
            "steps": [
                {"action": self.name, "description": f"Apply {self.description}"}
            ],
        }

    def _new_plan_id(self) -> str:
        return str(uuid.uuid4())
