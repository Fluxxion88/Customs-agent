"""Detect and map input columns by header name (fuzzy match).

Accepts any input file format and returns a unified column mapping
so the pipeline doesn't depend on hardcoded column indices.
"""

from dataclasses import dataclass


# Canonical field names used throughout the pipeline
FIELD_NAME_RU = "name_ru"
FIELD_NAME_EN = "name_en"
FIELD_BRAND = "brand"
FIELD_TYPE = "type"
FIELD_COLOR_SIZE = "color_size"
FIELD_URL = "url"
FIELD_FIO = "fio"
FIELD_LAST_NAME = "last_name"
FIELD_FIRST_NAME = "first_name"
FIELD_PATRONYMIC = "patronymic"
FIELD_PHONE = "phone"
FIELD_EMAIL = "email"
FIELD_INDEX = "postal_index"
FIELD_REGION = "region"
FIELD_CITY = "city"
FIELD_ADDRESS = "address"
FIELD_PASSPORT_SERIES = "passport_series"
FIELD_PASSPORT_NUMBER = "passport_number"
FIELD_PASSPORT_DATE = "passport_date"
FIELD_PASSPORT_ISSUER = "passport_issuer"
FIELD_BIRTH_DATE = "birth_date"
FIELD_INN = "inn"
FIELD_ORDER_NUM = "order_num"
FIELD_TRACKING = "tracking"
FIELD_QUANTITY = "quantity"
FIELD_UNIT_COST = "unit_cost"
FIELD_POSITION_COST = "position_cost"
FIELD_TOTAL_COST = "total_cost"
FIELD_CURRENCY = "currency"
FIELD_WEIGHT = "weight"
FIELD_TOTAL_WEIGHT = "total_weight"
FIELD_SENDER = "sender"
FIELD_TNVED_CODE = "tnved_code"
FIELD_PRODUCT_NAME = "product_name"  # combined name in ethalon format


# Each rule: (canonical_field, [keyword_patterns], priority)
# priority: lower = matched first when multiple fields compete for a column
# Patterns are checked as substrings in lowercased header.
# Patterns listed earlier in the list have higher priority.
_MATCH_RULES: list[tuple[str, list[str], int]] = [
    # Product fields
    (FIELD_NAME_RU, [
        "наименование товара на русском",
        "наименование на русском",
        "название товара на русском",
        "наименование товара на рус",
        "название на рус",
    ], 10),
    (FIELD_NAME_EN, [
        "наименование товара на англ",
        "название en",
        "название товара на англ",
        "наименование на англ",
        "name_en",
    ], 10),
    (FIELD_BRAND, [
        "бренд товара", "бренд", "brand", "марка",
    ], 10),
    (FIELD_TYPE, [
        "тип товара", "категория товара", "категория", "тип",
    ], 20),
    (FIELD_COLOR_SIZE, [
        "цвет/размер", "цвет размер", "цвет", "размер товара",
    ], 10),
    (FIELD_URL, [
        "ссылка на товар", "url товара", "ссылка", "url",
    ], 10),
    (FIELD_TNVED_CODE, [
        "код тн вэд", "тн вэд", "код тнвэд", "тнвэд", "tnved", "hts_code", "hts code", "hts", "hs code",
    ], 10),

    # Person fields
    (FIELD_FIO, [
        "фио получателя", "фио", "получатель",
    ], 10),
    (FIELD_LAST_NAME, [
        "фамилия в паспорте", "фамилия",
    ], 10),
    (FIELD_FIRST_NAME, [
        "имя в паспорте",
    ], 5),
    (FIELD_PATRONYMIC, [
        "отчество в паспорте", "отчество",
    ], 10),
    (FIELD_PHONE, [
        "телефон получателя", "телефон",
    ], 10),
    (FIELD_EMAIL, [
        "емейл", "email", "e-mail", "эл.почта", "электронная почта",
    ], 10),

    # Address fields
    (FIELD_INDEX, [
        "индекс",
    ], 10),
    (FIELD_REGION, [
        "область", "регион", "край",
    ], 10),
    (FIELD_CITY, [
        "город",
    ], 10),
    (FIELD_ADDRESS, [
        "адрес получателя", "адрес",
    ], 10),

    # Document fields
    (FIELD_PASSPORT_SERIES, [
        "серияпаспорта", "серия паспорта", "серия",
    ], 10),
    (FIELD_PASSPORT_NUMBER, [
        "номер паспорта",
    ], 10),
    (FIELD_PASSPORT_DATE, [
        "дата выдачи",
    ], 10),
    (FIELD_PASSPORT_ISSUER, [
        "орган выдачи", "кем выдан",
    ], 10),
    (FIELD_BIRTH_DATE, [
        "дата рождения",
    ], 10),
    (FIELD_INN, [
        "идентификационный налоговый номер", "инн",
    ], 10),

    # Order/shipment fields
    (FIELD_ORDER_NUM, [
        "номер отправления", "номер им", "номер заказа",
    ], 10),
    (FIELD_TRACKING, [
        "трекинг", "номер накладной сдэк", "накладная сдэк",
        "номер накладной", "номер заказа", "tracking",
    ], 10),
    (FIELD_QUANTITY, [
        "количество единиц", "количество", "кол-во",
    ], 10),
    (FIELD_UNIT_COST, [
        "стоимость ед", "стоимость за ед", "объявленная стоимость за ед",
        "объявленная стоимость товара", "стоимость товара", "цена за единицу",
        "цена за ед", "цена",
    ], 10),
    (FIELD_POSITION_COST, [
        "стоимость позиции", "объявленная стоимость позиции",
    ], 10),
    (FIELD_TOTAL_COST, [
        "общая стоимость", "стоимость посылки", "стоимость накладной",
    ], 10),
    (FIELD_CURRENCY, [
        "валюта",
    ], 10),
    (FIELD_WEIGHT, [
        "вес брутто", "вес позиции", "вес посылки", "вес",
    ], 10),
    (FIELD_TOTAL_WEIGHT, [
        "общий вес", "вес с ту",
    ], 10),
    (FIELD_SENDER, [
        "отправитель по awb", "отправитель",
    ], 10),

    # Combined product name (ethalon format — already has ru+en)
    (FIELD_PRODUCT_NAME, [
        "наименование товара",
        "product_name", "product name", "item name", "item_name", "product title",
    ], 50),  # low priority: only matches if name_ru/name_en didn't claim it
]

# "Имя" is tricky — it clashes with "Имя в паспорте" and other headers.
# We handle it specially: only match bare "Имя" if it's an exact match.
_EXACT_MATCH_OVERRIDES = {
    "имя": FIELD_FIRST_NAME,
    # Точное "телефон" должно победить подстроку "телефон получателя",
    # иначе колонка "Тип телефона получателя" перехватывает поле у настоящего "Телефон".
    "телефон": FIELD_PHONE,
}

# Headers to completely ignore (never match to any field)
_IGNORE_HEADERS = {
    "комментарий ии",
    "комментарий ai",
}


@dataclass
class DetectedFormat:
    """Result of column detection."""
    format_name: str  # "44col", "38col_ethalon", "unknown"
    col_count: int
    field_map: dict[str, int]  # canonical_field -> 0-based column index
    headers: list[str]

    def get(self, field: str, default=None) -> int | None:
        """Get column index for a field, or default."""
        return self.field_map.get(field, default)

    def has(self, field: str) -> bool:
        return field in self.field_map

    def extract(self, row: list, field: str, default=None):
        """Extract a value from a row by field name."""
        idx = self.field_map.get(field)
        if idx is None or idx >= len(row):
            return default
        val = row[idx]
        return val if val is not None else default


def _normalize(header: str) -> str:
    """Normalize header for matching."""
    if header is None:
        return ""
    return str(header).strip().lower()


def detect_columns(headers: list[str]) -> DetectedFormat:
    """Detect column mapping from header names.

    Args:
        headers: list of header strings (0-indexed)

    Returns:
        DetectedFormat with field_map mapping canonical names to column indices
    """
    col_count = len(headers)
    norm_headers = [_normalize(h) for h in headers]

    field_map: dict[str, int] = {}
    claimed_cols: set[int] = set()  # columns already assigned

    # Sort rules by priority (lower = first)
    sorted_rules = sorted(_MATCH_RULES, key=lambda r: r[2])

    for field, patterns, _prio in sorted_rules:
        if field in field_map:
            continue  # already found

        best_col = None
        best_pattern_rank = len(patterns)  # lower = better

        for col_i, norm_h in enumerate(norm_headers):
            if col_i in claimed_cols:
                continue
            if not norm_h:
                continue
            if norm_h in _IGNORE_HEADERS:
                continue

            # Check exact match overrides first
            if norm_h in _EXACT_MATCH_OVERRIDES:
                if _EXACT_MATCH_OVERRIDES[norm_h] == field:
                    best_col = col_i
                    best_pattern_rank = -1
                    break
                continue

            # Check substring patterns
            for pat_rank, pattern in enumerate(patterns):
                if pat_rank >= best_pattern_rank:
                    break  # won't improve
                if pattern in norm_h:
                    best_col = col_i
                    best_pattern_rank = pat_rank
                    break  # this col matches; but keep searching other cols
                    # for a potentially better pattern rank — actually no,
                    # we break because earlier patterns are higher priority

        if best_col is not None:
            field_map[field] = best_col
            claimed_cols.add(best_col)

    # Determine format
    if col_count == 44:
        fmt = "44col"
    elif col_count == 38:
        fmt = "38col_ethalon"
    else:
        fmt = "unknown"

    # Post-processing: if we found both name_ru AND product_name on different columns,
    # the product_name column is likely the English name (e.g., 44-col format where
    # col 27 = "Наименование товара на русском языке" and col 28 = "Наименование товара")
    if FIELD_NAME_RU in field_map and FIELD_PRODUCT_NAME in field_map:
        if FIELD_NAME_EN not in field_map:
            field_map[FIELD_NAME_EN] = field_map.pop(FIELD_PRODUCT_NAME)
        else:
            del field_map[FIELD_PRODUCT_NAME]

    result = DetectedFormat(
        format_name=fmt,
        col_count=col_count,
        field_map=field_map,
        headers=headers,
    )

    return result


def extract_row_dicts(rows: list[list], fmt: DetectedFormat) -> list[dict]:
    """Extract standardized row dicts for Phase 2/3 from any format.

    If the file has separate name_ru/name_en columns → use standard extraction.
    If it only has a combined product_name column (ethalon-like) → parse it.
    This works regardless of column count (38, 39, 44, 100, etc.).
    """
    # Decide extraction strategy: if we have name_ru as a separate column, use standard.
    # If we only have product_name (combined "RU (EN)"), use ethalon-style parsing.
    use_ethalon = not fmt.has(FIELD_NAME_RU) and fmt.has(FIELD_PRODUCT_NAME)

    result = []
    for row in rows:
        if use_ethalon:
            d = _extract_from_ethalon(row, fmt)
        else:
            d = _extract_from_standard(row, fmt)
        result.append(d)
    return result


def _extract_from_standard(row: list, fmt: DetectedFormat) -> dict:
    """Extract from 44-col or unknown format with separate columns."""
    return {
        "type": str(fmt.extract(row, FIELD_TYPE) or ""),
        "brand": str(fmt.extract(row, FIELD_BRAND) or ""),
        "color_size": str(fmt.extract(row, FIELD_COLOR_SIZE) or ""),
        "name_ru": str(fmt.extract(row, FIELD_NAME_RU) or ""),
        "name_en": str(fmt.extract(row, FIELD_NAME_EN) or ""),
    }


def _extract_from_ethalon(row: list, fmt: DetectedFormat) -> dict:
    """Extract from 38-col ethalon format.

    The product name is combined: "Enriched RU (English name)".
    We need to split it back into name_ru and name_en for classification.
    Also infer type and brand from the Russian part.
    """
    combined = str(fmt.extract(row, FIELD_PRODUCT_NAME) or "")

    name_ru = combined
    name_en = ""

    # Split on last occurrence of " (" to separate ru and en parts
    # Pattern: "Russian name (English name)"
    paren_start = combined.rfind(" (")
    if paren_start > 0 and combined.endswith(")"):
        name_ru = combined[:paren_start]
        name_en = combined[paren_start + 2:-1]

    # Try to infer type from the beginning of name_ru
    product_type = ""
    type_keywords = [
        "Духи", "Парфюмерная вода", "Туалетная вода", "Одеколон",
        "Сумка", "Женская сумка", "Рюкзак", "Кошелек", "Клатч",
        "Свитер", "Джемпер", "Кардиган", "Костюм", "Платье",
        "Брюки", "Куртка", "Пальто", "Рубашка", "Футболка",
        "Кроссовки", "Ботинки", "Туфли", "Часы",
    ]
    name_ru_lower = name_ru.lower()
    for kw in type_keywords:
        if name_ru_lower.startswith(kw.lower()):
            product_type = kw
            break

    # Try to infer brand — typically after material/type info, before comma
    brand = ""
    # Words to skip when extracting brand (type names, materials, descriptors)
    _skip_words = {
        "духи", "парфюмерная", "вода", "туалетная", "одеколон",
        "сумка", "сумки", "женская", "женские", "мужская", "мужской",
        "детская", "детский", "кожа", "текстиль", "кроссбоди",
        "свитер", "джемпер", "костюм", "спортивный", "синтетика",
        "из", "шерсти", "хлопка", "женский",
    }
    comma_pos = name_ru.find(",")
    if comma_pos > 0:
        before_comma = name_ru[:comma_pos].strip()
        words = before_comma.split()
        brand_words = []
        for w in reversed(words):
            if w.lower() in _skip_words:
                break
            brand_words.insert(0, w)
        brand = " ".join(brand_words)

    return {
        "type": product_type,
        "brand": brand,
        "color_size": "",
        "name_ru": name_ru,
        "name_en": name_en,
    }


def extract_urls(rows: list[list], fmt: DetectedFormat) -> list[str]:
    """Extract product URLs from rows."""
    return [str(fmt.extract(row, FIELD_URL) or "") for row in rows]


def print_detection_report(fmt: DetectedFormat):
    """Print what was detected for debugging."""
    print(f"  Format: {fmt.format_name} ({fmt.col_count} columns)")
    print(f"  Detected fields ({len(fmt.field_map)}):")
    for field, col_i in sorted(fmt.field_map.items(), key=lambda x: x[1]):
        header = fmt.headers[col_i] if col_i < len(fmt.headers) else "?"
        print(f"    {field:20s} -> col[{col_i}] \"{header}\"")

    # Check critical fields
    critical = [FIELD_URL, FIELD_PRODUCT_NAME, FIELD_NAME_RU]
    missing = [f for f in critical if not fmt.has(f)]
    if missing and not (fmt.has(FIELD_PRODUCT_NAME) or fmt.has(FIELD_NAME_RU)):
        print(f"  WARNING: No product name column detected!")
    if not fmt.has(FIELD_URL):
        print(f"  WARNING: No URL column detected — Phase 1 will skip fetching")
