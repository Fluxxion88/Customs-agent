"""Session manager for follow-up agent context."""

import time
import uuid
import threading
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SessionContext:
    status: str = "idle"
    pre_run_instruction: str = ""
    input_files: list = field(default_factory=list)
    parameters: dict = field(default_factory=dict)
    output: dict = field(default_factory=dict)
    current_version: int = 0


@dataclass
class Session:
    id: str
    created_at: float = field(default_factory=time.time)
    context: SessionContext = field(default_factory=SessionContext)
    chat_history: list = field(default_factory=list)
    versions: list = field(default_factory=list)
    pending_plans: dict = field(default_factory=dict)


class SessionManager:
    def __init__(self):
        self.sessions: dict = {}
        self._lock = threading.Lock()

    def create_session(self) -> str:
        session_id = uuid.uuid4().hex[:12]
        with self._lock:
            self.sessions[session_id] = Session(id=session_id)
        return session_id

    def get_session(self, session_id: str) -> Optional[Session]:
        return self.sessions.get(session_id)

    def get_or_create_session(self, task_id: str) -> Session:
        if task_id not in self.sessions:
            with self._lock:
                if task_id not in self.sessions:
                    self.sessions[task_id] = Session(id=task_id)
        return self.sessions[task_id]

    def update_context(self, session_id: str, updates: dict) -> None:
        session = self.get_or_create_session(session_id)
        for key, value in updates.items():
            if hasattr(session.context, key):
                setattr(session.context, key, value)

    def add_version(self, session_id: str, version: dict) -> None:
        session = self.get_or_create_session(session_id)
        # Replace if this version number already exists (no duplicates)
        v_num = version.get("version")
        existing_idx = next(
            (i for i, v in enumerate(session.versions) if v.get("version") == v_num), None
        )
        if existing_idx is not None:
            session.versions[existing_idx] = version
        else:
            session.versions.append(version)
        if v_num:
            session.context.current_version = v_num

    def add_chat_message(self, session_id: str, role: str, content: str,
                         is_prerun: bool = False, plan: dict = None) -> dict:
        session = self.get_or_create_session(session_id)
        msg = {
            "id": uuid.uuid4().hex[:8],
            "role": role,
            "content": content,
            "timestamp": time.time(),
            "is_prerun": is_prerun,
        }
        if plan:
            msg["plan"] = plan
        session.chat_history.append(msg)
        return msg

    def store_plan(self, session_id: str, plan: dict) -> None:
        session = self.get_or_create_session(session_id)
        session.pending_plans[plan["plan_id"]] = plan

    def get_plan(self, session_id: str, plan_id: str) -> Optional[dict]:
        session = self.get_or_create_session(session_id)
        return session.pending_plans.get(plan_id)

    def remove_plan(self, session_id: str, plan_id: str) -> None:
        session = self.get_or_create_session(session_id)
        session.pending_plans.pop(plan_id, None)

    def reset_session(self, session_id: str) -> None:
        with self._lock:
            self.sessions[session_id] = Session(id=session_id)

    def render_context_markdown(self, session_id: str) -> str:
        session = self.get_or_create_session(session_id)
        ctx = session.context

        lines = ["# Session Context", ""]

        if ctx.pre_run_instruction:
            lines += ["## Pre-Run Instruction", f'"{ctx.pre_run_instruction}"', ""]

        lines += ["## Current State", f"- status: {ctx.status}", ""]

        if ctx.input_files:
            lines += ["## Input Files"]
            for f in ctx.input_files:
                lines.append(f"- {f.get('filename', 'unknown')}: {f.get('path', '')}")
            lines.append("")

        if ctx.parameters:
            lines += ["## Parameters Used"]
            for k, v in ctx.parameters.items():
                lines.append(f"- {k}: {v}")
            lines.append("")

        if ctx.output:
            lines += [
                "## Output",
                f"- current_version: v{ctx.current_version}",
                f"- file_path: {ctx.output.get('path', 'none')}",
                f"- file_type: {ctx.output.get('type', 'unknown')}",
                f"- key_data: {ctx.output.get('key_data', '')}",
                "",
            ]

        if session.versions:
            lines += ["## Version History"]
            for v in session.versions:
                lines.append(f"- v{v.get('version', '?')}: {v.get('change', 'change')}")
            lines.append("")

        recent = session.chat_history[-5:]
        if recent:
            lines += ["## Recent Chat History"]
            for msg in recent:
                role = "User" if msg["role"] == "user" else "Agent"
                content_short = str(msg.get("content", ""))[:80]
                lines.append(f"- {role}: {content_short}")

        return "\n".join(lines)
