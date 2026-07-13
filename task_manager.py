"""Background task manager with auto-cleanup."""

import os
import time
import threading
import uuid
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Task:
    task_id: str
    input_path: str
    output_path: str = ""
    filename: str = ""
    mode: str = "fill"
    status: str = "uploaded"  # uploaded / queued / processing / completed / failed / cancelled
    progress: dict = field(default_factory=dict)  # {"current": N, "total": M}
    phase: str = ""
    logs: list = field(default_factory=list)
    last_logs: list = field(default_factory=list)   # capped at MAX_STORED_LOGS for polling
    phase_status: str = ""                          # latest human-readable phase line
    created_at: float = field(default_factory=time.time)
    total_rows: int = 0
    processed_rows: int = 0
    verified: int = 0
    flagged: int = 0
    elapsed_seconds: float = 0.0
    has_codes: bool = False
    sheet_count: int = 1
    code_base: str = "eu"
    custom_filename: str = ""
    error: str = ""
    stats: dict = field(default_factory=dict)
    run_id: int | None = None
    _start_time: float = 0.0


class CancelledError(Exception):
    """Raised when a task is cancelled mid-processing."""
    pass


MAX_TASKS = 3
MAX_STORED_LOGS = 30


class TaskManager:
    """Manages background processing tasks with auto-cleanup."""

    def __init__(self, max_age_seconds: int | None = 86400):
        self.tasks: dict[str, Task] = {}
        self._lock = threading.Lock()
        self._max_age = max_age_seconds
        if self._max_age is not None:
            self._start_cleanup()

    def create_task(self, input_path: str, filename: str = "",
                    total_rows: int = 0, has_codes: bool = False,
                    sheet_count: int = 1) -> Task:
        task_id = uuid.uuid4().hex[:8]
        task = Task(
            task_id=task_id,
            input_path=input_path,
            filename=filename,
            total_rows=total_rows,
            has_codes=has_codes,
            sheet_count=sheet_count,
        )
        with self._lock:
            self.tasks[task_id] = task
        return task

    def get_task(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

    def active_count(self) -> int:
        """Count tasks that are actively occupying a slot (uploaded or processing)."""
        return sum(1 for t in self.tasks.values() if t.status in ("uploaded", "processing"))

    def processing_count(self) -> int:
        """Count tasks currently processing."""
        return sum(1 for t in self.tasks.values() if t.status == "processing")

    def is_any_processing(self) -> bool:
        return self.processing_count() > 0

    def get_all_tasks(self) -> list[dict]:
        """Return summary of all active tasks for /api/tasks."""
        result = []
        for t in self.tasks.values():
            d = {
                "task_id": t.task_id,
                "filename": t.filename,
                "status": t.status,
                "total_rows": t.total_rows,
                "processed_rows": t.processed_rows,
                "verified": t.verified,
                "flagged": t.flagged,
                "elapsed_seconds": round(t.elapsed_seconds, 1),
                "code_base": t.code_base,
                "phase": t.phase,
                "error": t.error,
            }
            if t.status == "completed" and t.output_path:
                d["output_file"] = t.custom_filename or f"classified_{t.filename}"
            if t.status == "processing" and t._start_time:
                d["elapsed_seconds"] = round(time.time() - t._start_time, 1)
            result.append(d)
        return result

    def cancel_task(self, task_id: str) -> bool:
        task = self.tasks.get(task_id)
        if task and task.status in ("processing", "queued"):
            task.status = "cancelled"
            return True
        return False

    def remove_task(self, task_id: str) -> bool:
        """Remove a task (for clearing finished files from sidebar)."""
        with self._lock:
            task = self.tasks.pop(task_id, None)
        if task:
            for path in [task.input_path, task.output_path]:
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            return True
        return False

    def make_cancel_check(self, task: Task):
        """Return a callable that raises CancelledError if task was cancelled."""
        def check():
            if task.status == "cancelled":
                raise CancelledError("Task cancelled by user")
        return check

    def make_callback(self, task: Task):
        """Return a pipeline callback that updates task state."""
        def callback(event: dict):
            event_type = event.get("type", "log")

            if event_type == "log":
                line = event.get("line", "")
                task.logs.append(line)
                task.last_logs.append(line)
                if len(task.last_logs) > MAX_STORED_LOGS:
                    task.last_logs = task.last_logs[-MAX_STORED_LOGS:]
                if line.strip():
                    task.phase_status = line
                # Count verified/flagged from log lines
                if line.startswith("\U0001f7e2"):  # 🟢
                    task.verified += 1
                elif line.startswith("\U0001f7e1"):  # 🟡
                    task.flagged += 1
                # Detect phase from log content
                if "Phase 1.5" in line:
                    task.phase = "Extracting data"
                elif "Phase 1" in line:
                    task.phase = "Fetching URLs"
                elif "Phase 2" in line:
                    task.phase = "Categorizing"
                elif "Phase 3" in line or "Phase 4" in line:
                    task.phase = "Classifying"
                elif "Phase 5" in line:
                    task.phase = "Assembling"

            elif event_type == "progress":
                current = event.get("current", 0)
                total = event.get("total", 0)
                task.progress = {"current": current, "total": total}
                task.processed_rows = current
                if total > 0:
                    task.total_rows = total

            elif event_type == "complete":
                task.stats = event.get("stats", {})
                task.run_id = task.stats.get("run_id")
                task.status = "completed"
                task.phase = "Done"
                if task._start_time:
                    task.elapsed_seconds = time.time() - task._start_time
                # Final counts from stats
                task.verified = task.stats.get("verified_count", task.verified)
                task.flagged = task.stats.get("flagged_count", task.flagged)
                task.processed_rows = task.total_rows

            elif event_type == "error":
                task.error = event.get("line", "Unknown error")
                task.status = "failed"

            # heartbeat: ignore

        return callback

    def _start_cleanup(self):
        def cleanup_loop():
            while True:
                time.sleep(300)  # check every 5 min
                now = time.time()
                with self._lock:
                    expired = [
                        tid for tid, t in self.tasks.items()
                        if now - t.created_at > self._max_age
                    ]
                    for tid in expired:
                        task = self.tasks.pop(tid, None)
                        if task:
                            for path in [task.input_path, task.output_path]:
                                if path and os.path.exists(path):
                                    try:
                                        os.remove(path)
                                    except OSError:
                                        pass
                            print(f"  [cleanup] Removed expired task {tid}")

        t = threading.Thread(target=cleanup_loop, daemon=True)
        t.start()
