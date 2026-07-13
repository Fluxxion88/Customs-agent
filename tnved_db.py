"""TNVED code database: load, cache, validate."""

import json
import threading
from datetime import datetime

from config import TNVED_DB_PATH

_local = threading.local()  # Per-thread storage: _local.db, _local.db_path

ECOMMERCE_GROUPS = [
    "21", "33", "34", "42", "61", "62", "64", "65",
    "69", "71", "82", "83", "84", "85", "91", "94", "95", "96",
]


def set_db_path(path: str):
    """Switch to a different code database for this thread. Resets the thread-local cache."""
    if getattr(_local, "db_path", None) != path:
        _local.db = None
        _local.db_path = path


def _load():
    if getattr(_local, "db", None) is not None:
        return _local.db
    path = getattr(_local, "db_path", None) or TNVED_DB_PATH
    with open(path, "r", encoding="utf-8") as f:
        _local.db = json.load(f)
    _local.db_path = path
    return _local.db


def check_freshness():
    """Warn if the database is older than 90 days."""
    db = _load()
    date_str = db.get("date", "")
    if not date_str:
        print("WARNING: TNVED database has no date field")
        return
    try:
        db_date = datetime.strptime(date_str, "%Y%m%d")
        age = (datetime.now() - db_date).days
        if age > 90:
            print(f"WARNING: TNVED database is {age} days old (date: {date_str})")
    except ValueError:
        print(f"WARNING: Cannot parse TNVED date: {date_str}")


def get_codes_for_group(group: str) -> list[dict]:
    """Return list of {'code': ..., 'desc': ...} for a TNVED chapter group."""
    db = _load()
    return db.get("groups", {}).get(group, [])


def get_ecommerce_codes() -> list[dict]:
    """Return all codes from common e-commerce groups."""
    result = []
    for g in ECOMMERCE_GROUPS:
        result.extend(get_codes_for_group(g))
    return result


def code_exists(code: str) -> bool:
    """Check if a 10-digit code exists in the database."""
    db = _load()
    for group_codes in db.get("groups", {}).values():
        for entry in group_codes:
            if entry["code"] == code:
                return True
    return False


def get_all_groups() -> list[str]:
    """Return all available group keys."""
    db = _load()
    return list(db.get("groups", {}).keys())
