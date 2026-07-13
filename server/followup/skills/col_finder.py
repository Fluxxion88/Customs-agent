"""Shared fuzzy column finder for xlsx skill files.

All skill modules should import find_column() from here instead of
rolling their own header-search logic.
"""

# Aliases: what the user/LLM might say → what the header might actually say
_ALIASES: dict[str, list[str]] = {
    "tn_ved_code": ["код тн вэд", "тн вэд", "tnved", "hs_code", "hs code",
                    "code_tnved", "код тнвэд", "tn ved", "код", "тнвэд"],
    "код тн вэд":  ["код тн вэд", "тн вэд", "tnved", "hs_code", "hs code",
                    "code_tnved", "код тнвэд", "tn ved", "код", "тнвэд"],
    "status":      ["status", "статус", "result", "результат"],
    "comment":     ["comment", "комментарий", "примечание", "comments", "note"],
    "product":     ["product", "товар", "наименование", "name", "product_name", "название"],
    "code":        ["код тн вэд", "тн вэд", "tnved", "hs_code", "code_tnved", "код", "тнвэд"],
    "код":         ["код тн вэд", "тн вэд", "tnved", "hs_code", "code_tnved", "код", "тнвэд"],
}

# Keywords that hint "this target is the HS/TN VED code column"
_CODE_HINTS = {"код", "code", "тн", "hs", "tnved"}


def find_column(ws, target_name: str) -> int | None:
    """Find column index (1-based) by fuzzy matching header name.

    Search order:
      1. Exact match (case-insensitive)
      2. Alias table lookup (e.g. "tn_ved_code" matches "Код ТН ВЭД")
      3. Substring contains match
      4. Data-pattern fallback for code-like targets (10-digit numbers)

    Returns 1-based column index or None.
    """
    target_lower = target_name.lower().strip()

    headers: dict[int, str] = {}
    for col in range(1, ws.max_column + 1):
        val = ws.cell(1, col).value
        if val is not None:
            headers[col] = str(val).strip()

    # 1. Exact match
    for col, header in headers.items():
        if header.lower() == target_lower:
            return col

    # 2. Alias match
    aliases = _ALIASES.get(target_lower, [target_lower])
    for col, header in headers.items():
        header_lower = header.lower()
        for alias in aliases:
            if alias in header_lower or header_lower in alias:
                return col

    # 3. Substring contains
    for col, header in headers.items():
        header_lower = header.lower()
        if target_lower in header_lower or header_lower in target_lower:
            return col

    # 4. Data-pattern fallback: look for a column with 10-digit numbers
    if any(kw in target_lower for kw in _CODE_HINTS):
        for col in sorted(headers):
            for row in range(2, min(6, ws.max_row + 1)):
                val = ws.cell(row, col).value
                val_str = str(val).strip() if val is not None else ""
                if len(val_str) == 10 and val_str.isdigit():
                    return col

    return None


def find_code_column(ws) -> int | None:
    """Find the HS/TN VED code column."""
    result = find_column(ws, "tn_ved_code")
    if result:
        return result
    # Broader data-pattern search
    for col in range(1, min(ws.max_column + 1, 40)):
        val = str(ws.cell(2, col).value or "").strip()
        if len(val) >= 8 and val.isdigit():
            return col
    return None


def find_status_column(ws) -> int | None:
    return find_column(ws, "status")


def find_comment_column(ws) -> int | None:
    return find_column(ws, "comment")


def get_headers(ws) -> dict[int, str]:
    """Return {col_index: header_str} for all non-empty header cells."""
    return {
        col: str(ws.cell(1, col).value or "").strip()
        for col in range(1, ws.max_column + 1)
        if ws.cell(1, col).value is not None
    }
