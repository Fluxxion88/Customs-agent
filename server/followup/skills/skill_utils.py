"""Utility: create a versioned copy of the output file."""

import os
import re
import shutil


def make_version_filename(session_context: dict, new_version: int) -> str:
    """Generate display filename for a new version using user's custom name or original output name."""
    custom = session_context.get("parameters", {}).get("custom_filename", "")
    if not custom and isinstance(session_context.get("output"), dict):
        custom = session_context["output"].get("filename", "")
    if not custom:
        custom = "output.xlsx"
    base = re.sub(r'\.[Xx][Ll][Ss][Xx]$', '', custom)
    base = re.sub(r'_v\d+$', '', base)
    return f"{base}_v{new_version}.xlsx"


def safe_versioned_copy(current_path: str, output_dir: str, context: dict, current_version: int) -> tuple:
    """Copy the current output file to a NEW file with incremented version.

    Returns (new_path, new_filename, new_version).
    NEVER returns the same path as current_path.
    """
    new_version = current_version + 1

    # Determine base filename
    custom = context.get("parameters", {}).get("custom_filename", "")
    if not custom:
        custom = context.get("output", {}).get("filename", "")
    if not custom:
        custom = os.path.basename(current_path)

    # Remove .xlsx extension
    base = custom
    if base.lower().endswith(".xlsx"):
        base = base[:-5]

    # Remove existing _vN suffix
    base = re.sub(r'_v\d+$', '', base)

    # Build new filename
    new_filename = f"{base}_v{new_version}.xlsx"
    new_path = os.path.join(output_dir, new_filename)

    # SAFETY: if new_path == current_path, add extra suffix
    if os.path.abspath(new_path) == os.path.abspath(current_path):
        new_filename = f"{base}_v{new_version}_{os.getpid()}.xlsx"
        new_path = os.path.join(output_dir, new_filename)

    # COPY the file
    shutil.copy2(current_path, new_path)

    print(f"[COPY] {current_path} → {new_path}")
    print(f"[COPY] Original exists: {os.path.exists(current_path)}, Copy exists: {os.path.exists(new_path)}")
    print(f"[COPY] Same file? {os.path.abspath(new_path) == os.path.abspath(current_path)}")

    return new_path, new_filename, new_version
