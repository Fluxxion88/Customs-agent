"""Route and execute follow-up skills."""

import os
import sys

# Ensure project root is importable
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from server.followup.skills import change_code, mark_status, edit_cell, bulk_edit_xlsx

OUTPUT_DIR = os.path.join(_ROOT, "outputs")


def _apply_display_filename(result: dict, ctx: dict) -> dict:
    """Rename versioned output file to use custom_filename base if available."""
    if not result.get("success") or not result.get("new_file_path"):
        return result
    custom_filename = ctx.get("parameters", {}).get("custom_filename", "")
    if not custom_filename:
        return result
    version = result.get("new_version", 1)
    # Strip .xlsx suffix from custom_filename base
    base = custom_filename
    if base.lower().endswith(".xlsx"):
        base = base[:-5]
    new_display_name = f"{base}_v{version}.xlsx"
    old_path = result["new_file_path"]
    new_path = os.path.join(os.path.dirname(old_path), new_display_name)
    if old_path != new_path and os.path.exists(old_path):
        try:
            os.rename(old_path, new_path)
            result["new_file_path"] = new_path
            result["new_filename"] = new_display_name
        except OSError:
            pass  # Keep original name if rename fails
    return result


def execute_skill(skill_id: str, params: dict, session_context: dict,
                  task_manager=None, task_id: str = "") -> dict:
    """Route to correct skill and execute."""

    ctx = {
        "output": session_context.get("output", {}),
        "current_version": session_context.get("current_version", 1),
        "parameters": session_context.get("parameters", {}),
        "input_files": session_context.get("input_files", []),
    }

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if skill_id == "change-code":
        return _apply_display_filename(change_code.execute(params, ctx, OUTPUT_DIR), ctx)

    elif skill_id == "mark-verified":
        return _apply_display_filename(mark_status.execute(params, ctx, OUTPUT_DIR, mark_as="verified"), ctx)

    elif skill_id == "mark-flagged":
        return _apply_display_filename(mark_status.execute(params, ctx, OUTPUT_DIR, mark_as="flagged"), ctx)

    elif skill_id == "edit-cell":
        return _apply_display_filename(edit_cell.execute(params, ctx, OUTPUT_DIR), ctx)

    elif skill_id == "rerun-with-changes":
        # Full pipeline rerun
        overrides = params.get("overrides", {})
        input_files = ctx.get("input_files", [])
        if not input_files:
            return {"success": False, "error": "No input files in session context"}

        input_path = input_files[0].get("path", "") if isinstance(input_files[0], dict) else ""
        if not input_path or not os.path.exists(input_path):
            return {"success": False, "error": "Input file not found"}

        current_version = ctx.get("current_version", 1)
        new_version = current_version + 1
        new_filename = f"{task_id}_output_v{new_version}.xlsx"
        new_path = os.path.join(OUTPUT_DIR, new_filename)

        code_base = overrides.get("code_base", ctx.get("parameters", {}).get("code_base", "eu"))

        try:
            from pipeline_runner import run_pipeline_with_callbacks
            logs = []

            def cb(event):
                if event.get("type") == "log":
                    logs.append(event.get("line", ""))

            stats = run_pipeline_with_callbacks(
                input_path=input_path,
                output_path=new_path,
                callback=cb,
                mode="fill",
                code_base=code_base,
            )

            return {
                "success": True,
                "new_file_path": new_path,
                "new_filename": new_filename,
                "new_version": new_version,
                "file_size": os.path.getsize(new_path) if os.path.exists(new_path) else 0,
                "changes_summary": f"Pipeline rerun with {overrides}",
                "stats": stats or {},
            }
        except Exception as e:
            return {"success": False, "error": f"Pipeline error: {str(e)[:200]}"}

    elif skill_id == "replace-text":
        return _apply_display_filename(edit_cell.execute(params, ctx, OUTPUT_DIR), ctx)

    elif skill_id == "bulk-edit-xlsx":
        return _apply_display_filename(bulk_edit_xlsx.execute(params, ctx, OUTPUT_DIR), ctx)

    else:
        return {"success": False, "error": f"Unknown skill: {skill_id}"}
