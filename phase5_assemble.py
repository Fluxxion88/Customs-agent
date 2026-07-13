"""Phase 5: Assemble output Excel in ethalon format (38 columns)."""

import json

import openpyxl
from openpyxl.styles import PatternFill

from column_detector import (
    FIELD_ADDRESS,
    FIELD_BIRTH_DATE,
    FIELD_CITY,
    FIELD_CURRENCY,
    FIELD_EMAIL,
    FIELD_FIO,
    FIELD_FIRST_NAME,
    FIELD_INDEX,
    FIELD_INN,
    FIELD_LAST_NAME,
    FIELD_NAME_EN,
    FIELD_ORDER_NUM,
    FIELD_PASSPORT_DATE,
    FIELD_PASSPORT_ISSUER,
    FIELD_PASSPORT_NUMBER,
    FIELD_PASSPORT_SERIES,
    FIELD_PATRONYMIC,
    FIELD_PHONE,
    FIELD_POSITION_COST,
    FIELD_QUANTITY,
    FIELD_REGION,
    FIELD_SENDER,
    FIELD_TOTAL_COST,
    FIELD_TOTAL_WEIGHT,
    FIELD_TRACKING,
    FIELD_UNIT_COST,
    FIELD_URL,
    FIELD_WEIGHT,
    DetectedFormat,
)
from column_detector import FIELD_TNVED_CODE
from config import COLUMN_MAPPING_PATH, CONFLICT_FILL_COLOR
from utils import normalize_number, normalize_phone, split_fio, upper_transform

# Traffic light fills
FILL_VERIFIED = PatternFill(fill_type="solid", fgColor="C6EFCE")       # green
FILL_FLAGGED = PatternFill(fill_type="solid", fgColor="FFEB9C")        # yellow
FILL_VERIFIED_HIGH = PatternFill(fill_type="solid", fgColor="92D050")  # lime green (>300€)
FILL_FLAGGED_HIGH = PatternFill(fill_type="solid", fgColor="FFC000")   # orange (>300€)

PRICE_THRESHOLD = 300  # EUR


# Map ethalon column index -> canonical field name
# This replaces the hardcoded in_idx from column_mapping.json
_ETHALON_FIELD_MAP = {
    0: FIELD_ORDER_NUM,       # Номер отправления ИМ
    1: None,                  # Номер пломбы (null)
    2: FIELD_FIO,             # ФИО получателя
    3: FIELD_LAST_NAME,       # Фамилия
    4: FIELD_FIRST_NAME,      # Имя
    5: FIELD_PATRONYMIC,      # Отчество
    6: FIELD_INDEX,           # Индекс
    7: FIELD_REGION,          # Область
    8: FIELD_CITY,            # Город
    9: FIELD_ADDRESS,         # Адрес получателя
    10: FIELD_PHONE,          # Телефон
    11: FIELD_EMAIL,          # Емейл
    12: FIELD_PASSPORT_SERIES,  # Серияпаспорта
    13: FIELD_PASSPORT_NUMBER,  # Номер паспорта
    14: FIELD_PASSPORT_DATE,    # Дата выдачи
    15: FIELD_PASSPORT_ISSUER,  # Орган выдачи
    16: FIELD_BIRTH_DATE,       # Дата рождения
    17: FIELD_INN,              # ИНН
    18: FIELD_URL,              # Ссылка на товар
    19: "llm_name",           # Наименование товара (LLM)
    20: "llm_code",           # Код ТН ВЭД (LLM)
    21: FIELD_QUANTITY,         # Количество
    22: FIELD_UNIT_COST,        # Стоимость ед. товарной позиции
    23: FIELD_POSITION_COST,    # Стоимость позиции (= unit × quantity)
    24: FIELD_TOTAL_COST,       # Общая стоимость накладной (посылки)
    25: FIELD_CURRENCY,         # Валюта
    26: FIELD_WEIGHT,           # Вес брутто
    27: FIELD_TOTAL_WEIGHT,     # Общий вес
    28: FIELD_SENDER,           # Отправитель по AWB
    29: None,                   # № AWB (null)
    30: None,                   # Дата AWB (null)
    31: None,                   # Страна отправления (null)
    32: None,                   # Торгующая страна (null)
    33: None,                   # Условия поставки (null)
    34: None,                   # Код страны получателя (null)
    35: None,                   # Краткое наименование страны (null)
    36: None,                   # Код документа (null)
    37: FIELD_TRACKING,         # Номер накладной СДЭК
}

# Ethalon columns that need transforms
_TRANSFORMS = {
    22: "number",   # Стоимость ед.
    23: "number",   # Стоимость позиции
    24: "number",   # Общая стоимость
    25: "upper",    # Валюта
    26: "number",   # Вес брутто
    27: "number",   # Общий вес
}

# Ethalon headers (must match exactly, including trailing spaces)
_ETHALON_HEADERS = [
    "Номер отправления ИМ",
    "Номер пломбы",
    "ФИО получателя",
    "Фамилия ",  # trailing space!
    "Имя",
    "Отчество",
    "Индекс",
    "Область",
    "Город",
    "Адрес получателя",
    "Телефон",
    "Емейл",
    "Серияпаспорта",
    "Номер паспорта",
    "Дата выдачи",
    "Орган выдачи",
    "Дата рождения",
    "Идентификационный налоговый номер",
    "Ссылка на товар",
    "Наименование товара",
    "Код ТН ВЭД",
    "Количество единиц товара",
    "Стоимость ед. товарной позиции",
    "Стоимость позиции",
    "Общая стоимость накладной(посылки)",
    "Валюта Объявленной стоимости товара",
    "Вес брутто (Вес позиции)",
    "Общий Вес места (накладной)",
    "Отправитель по AWB",
    "№ AWB",
    "Дата AWB",
    "Страна отправления",
    "Торгующая страна",
    "Условия поставки",
    "Код страны получателя",
    "Краткое наименование страны получателя",
    "Код документа (паспорта)",
    "Номер накладной СДЭК",
]

ET_COL_COUNT = 38

# Column type map (1-indexed to match spec, converted to 0-indexed internally)
# None = leave as-is (empty columns), str/int/float = coerce
_COLUMN_TYPES = {
    0: str,    # Номер отправления ИМ
    1: None,   # Номер пломбы
    2: str,    # ФИО получателя
    3: str,    # Фамилия
    4: str,    # Имя
    5: str,    # Отчество
    6: str,    # Индекс (always str — may start with 0)
    7: str,    # Область (fill if available)
    8: str,    # Город
    9: str,    # Адрес получателя
    10: int,   # Телефон (79201385369)
    11: None,  # Емейл
    12: str,   # Серияпаспорта (always str — document number)
    13: str,   # Номер паспорта (always str)
    14: str,   # Дата выдачи
    15: str,   # Орган выдачи
    16: None,  # Дата рождения
    17: str,   # ИНН (always str — 12 digits, may start with 0)
    18: str,   # Ссылка на товар
    19: str,   # Наименование товара
    20: int,   # Код ТН ВЭД (number: 6109100000)
    21: int,   # Количество единиц товара
    22: float, # Стоимость ед. товарной позиции
    23: float, # Стоимость позиции
    24: float, # Общая стоимость накладной
    25: str,   # Валюта (EUR)
    26: float, # Вес брутто
    27: float, # Общий Вес места
    28: None,  # Отправитель по AWB
    29: None,  # № AWB
    30: None,  # Дата AWB
    31: None,  # Страна отправления
    32: None,  # Торгующая страна
    33: None,  # Условия поставки
    34: None,  # Код страны получателя
    35: None,  # Краткое наименование страны
    36: None,  # Код документа
    37: int,   # Номер накладной СДЭК
}


def _coerce_value(val, target_type):
    """Coerce a cell value to the target type, or return as-is on failure."""
    import math as _math
    if val is None:
        return None
    if isinstance(val, float) and _math.isnan(val):
        return None
    if target_type is None:
        return val
    if target_type is str:
        s = str(val)
        # Remove trailing .0 from float-converted strings
        if isinstance(val, float) and s.endswith(".0"):
            s = s[:-2]
        return s
    if target_type is int:
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return val
    if target_type is float:
        try:
            if isinstance(val, str):
                return float(val.replace(",", "."))
            return float(val)  # int 155 → 155.0
        except (ValueError, TypeError):
            return val
    return val


def _build_row(input_row, p3, fmt):
    """Build a single output row (38 cells)."""
    out = [None] * ET_COL_COUNT

    for et_idx in range(ET_COL_COUNT):
        field = _ETHALON_FIELD_MAP.get(et_idx)

        if field is None:
            out[et_idx] = None
        elif field == "llm_name":
            name_ru = p3.get("name_ru", "")
            name_en = str(fmt.extract(input_row, FIELD_NAME_EN) or "")
            if name_en and name_en in name_ru:
                out[et_idx] = name_ru
            elif name_en:
                out[et_idx] = f"{name_ru} ({name_en})"
            else:
                out[et_idx] = name_ru
        elif field == "llm_code":
            code = p3.get("code")
            if code is None or code == "":
                # api_error — leave empty for manual classification
                out[et_idx] = None
            else:
                try:
                    out[et_idx] = int(code)
                except (ValueError, TypeError):
                    out[et_idx] = code
        else:
            val = fmt.extract(input_row, field)
            transform = _TRANSFORMS.get(et_idx)
            if transform == "number":
                val = normalize_number(val)
            elif transform == "upper":
                val = upper_transform(val)
            out[et_idx] = val

    # Fallback: if position_cost (col 23) is empty but unit_cost and quantity exist, compute it
    if out[23] is None and out[22] is not None and out[21] is not None:
        try:
            out[23] = float(out[22]) * float(out[21])
        except (ValueError, TypeError):
            pass

    # ФИО splitting
    if not out[3] or (isinstance(out[3], float) and str(out[3]) == "nan"):
        fio = str(out[2] or "")
        last, first, patronymic = split_fio(fio)
        out[3] = last
        out[4] = first
        out[5] = patronymic

    # Phone normalization
    if out[10] is not None:
        out[10] = normalize_phone(out[10])

    return out


def _determine_row_status(new_code, original_code, p4_status):
    """Determine traffic-light status for a row.
    Returns: 'verified' or 'flagged'.
    """
    if p4_status == "CONFLICT":
        return "flagged"
    return "verified"


def _row_fill(status, high_price=False):
    """Return PatternFill for row status, or None."""
    if status == "verified":
        return FILL_VERIFIED_HIGH if high_price else FILL_VERIFIED
    elif status == "flagged":
        return FILL_FLAGGED_HIGH if high_price else FILL_FLAGGED
    return None


def _get_unit_price(row_data: list) -> float:
    """Extract unit price from output row (et_idx 22). Returns 0.0 if not parseable."""
    val = row_data[22]
    if val is None:
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def run_phase5(
    output_path: str,
    phase3_results: list[dict],
    phase4_results: list[dict],
    input_rows_raw: list[list],
    fmt: DetectedFormat,
    row_statuses: list[dict] | None = None,
):
    """Build output Excel from any input format.

    Args:
        row_statuses: optional list of dicts with 'status', 'original_code', 'comment'.
            If provided, uses traffic-light coloring and adds column 39 (AI comment).
            If None, falls back to legacy CONFLICT-only coloring.
    """
    print("Phase 5: Assembling output file...")

    use_demo_mode = row_statuses is not None

    output_rows = []
    for row_i, input_row in enumerate(input_rows_raw):
        p3 = phase3_results[row_i]
        p4 = phase4_results[row_i]

        out = _build_row(input_row, p3, fmt)

        if use_demo_mode:
            rs = row_statuses[row_i]
            status = rs["status"]
            comment = rs.get("comment", "")
        else:
            original_code = fmt.extract(input_row, FIELD_TNVED_CODE)
            status = _determine_row_status(out[20], original_code, p4.get("status", ""))
            comment = ""

        # Build reasoning strings: "{code} — {reasoning}" or fallback
        classify_code = str(p3.get("code", "") or "")
        classify_reasoning = p3.get("reasoning", "")
        gpt_text = f"{classify_code} — {classify_reasoning}" if classify_reasoning else classify_code

        verify_code = str(p4.get("verify_code", "") or "")
        verify_reasoning = p4.get("verify_reasoning", "")
        grok_text = f"{verify_code} — {verify_reasoning}" if verify_reasoning else verify_code

        arbiter_reasoning = p4.get("arbiter_reasoning", "")
        if arbiter_reasoning:
            sonnet_text = arbiter_reasoning
        elif any(x in p4.get("comment", "") for x in ["Decider"]):
            sonnet_text = p4.get("comment", "")
        else:
            sonnet_text = "Not invoked (codes matched)"

        output_rows.append({
            "data": out,
            "status": status,
            "comment": comment,
            "gpt_reasoning": gpt_text,
            "grok_reasoning": grok_text,
            "sonnet_reasoning": sonnet_text,
            "_orig_i": row_i,
        })

    # Sort by Код ТН ВЭД (et_idx 20) ascending
    output_rows.sort(key=lambda r: r["data"][20] or 0)
    sort_order = [r["_orig_i"] for r in output_rows]

    # Write Excel
    wb = openpyxl.Workbook()
    ws = wb.active

    # Write headers (38 standard + optional cols 39-42)
    headers = list(_ETHALON_HEADERS)
    if use_demo_mode:
        headers.append("Комментарий ИИ")
        headers.append("Classifier")
        headers.append("Verifier")
        headers.append("Decider")

    for col_i, header in enumerate(headers):
        ws.cell(row=1, column=col_i + 1, value=header)

    # Write data rows
    for row_i, row_data in enumerate(output_rows):
        excel_row = row_i + 2
        high_price = _get_unit_price(row_data["data"]) > PRICE_THRESHOLD
        fill = _row_fill(row_data["status"], high_price=high_price)

        # Append price tag to comment
        comment = row_data["comment"]
        if high_price:
            comment = f"{comment} [>300\u20ac]" if comment else "[>300\u20ac]"

        for col_i, val in enumerate(row_data["data"]):
            target_type = _COLUMN_TYPES.get(col_i)
            coerced = _coerce_value(val, target_type)
            cell = ws.cell(row=excel_row, column=col_i + 1, value=coerced)
            if fill:
                cell.fill = fill

        # Column 39: AI comment, columns 40-42: per-model reasoning
        if use_demo_mode:
            comment_cell = ws.cell(row=excel_row, column=39, value=comment)
            if fill:
                comment_cell.fill = fill

            for col_offset, key in enumerate(["gpt_reasoning", "grok_reasoning", "sonnet_reasoning"], start=40):
                reasoning_cell = ws.cell(row=excel_row, column=col_offset, value=row_data.get(key, ""))
                if fill:
                    reasoning_cell.fill = fill

    wb.save(output_path)
    print(f"Phase 5 done: saved {len(output_rows)} rows to {output_path}")
    return sort_order
