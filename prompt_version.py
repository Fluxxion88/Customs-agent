import hashlib
import os


def get_prompt_version(prompt_path: str) -> str:
    """SHA256[:12] от содержимого файла промпта. Меняется промпт — меняется версия."""
    if not os.path.exists(prompt_path):
        return "unknown"
    with open(prompt_path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]
