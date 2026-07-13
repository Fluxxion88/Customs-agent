"""Simulate risk filter on pipeline output Excel — no LLM calls needed.

Usage:
    python simulate_risk_filter.py <output.xlsx> [igor_corrected.xlsx]

Column layout (1-indexed, same in both files):
    1   = Номер отправления ИМ (ship_id)
    19  = Ссылка на товар (url)
    20  = Наименование товара (name)
    21  = Код ТН ВЭД (code)
    39  = Комментарий ИИ  (VERIFIED → "...confirmed...", CONFLICT → "Needs review..." / "No match...")
    40  = Classifier reasoning (GPT)
    41  = Verifier reasoning (Grok)
"""

import math
import sys
from collections import defaultdict

import openpyxl

from pipeline_runner import (
    KNOWN_GOOD_CATCHALL_CODES,
    UNCERTAINTY_MARKERS,
    normalize_code,
)

# Excel columns (1-indexed)
C_SHIP       = 1
C_URL        = 19
C_NAME       = 20
C_CODE       = 21
C_COMMENT    = 39
C_CLASSIFIER = 40
C_VERIFIER   = 41

WHITELIST_DESCRIPTIONS = {
    "7117900000": "бижутерия",
    "6505003000": "кепки",
    "6505009000": "шапки",
    "9004109900": "очки солнцезащитные",
    "4202229000": "сумки текстиль",
    "3301299100": "эфирные масла",
    "6115950000": "носки",
    "6111209000": "детский трикотаж",
    "6209200000": "детская ткань",
    "6112419000": "купальники жен",
    "6112319000": "плавки муж",
    "3303001000": "духи",
    "3303009000": "туалетная вода",
    "9503009909": "игрушки",
    "9615900000": "аксессуары для волос",
    "4203300000": "ремни",
    "6404199000": "обувь текстиль",
    "6403999800": "обувь кожа",
    "6109100000": "футболки хлопок",
}


def _str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def _is_verified(comment: str) -> bool:
    """VERIFIED rows have 'confirmed' in their comment; CONFLICT rows have 'Needs review' / 'No match'."""
    return "confirmed" in comment.lower()


def _extract_color_size(name: str) -> str:
    """Last 1-2 comma-separated parts of the product name, lowercased."""
    if "," not in name:
        return name.lower().strip()
    parts = [p.strip().lower() for p in name.split(",")]
    return ",".join(parts[-2:]) if len(parts) >= 2 else parts[-1]


def _apply_risk_logic(code: str, cls_reasoning: str, ver_reasoning: str) -> list[str]:
    """Return triggered risk reasons, or [] if clean."""
    if not code:
        return []
    if code in KNOWN_GOOD_CATCHALL_CODES:
        return []

    risks = []

    # Trigger A — catch-all code suffix or .90xx subheading
    if code.endswith(("9000", "9009", "8000", "8009")):
        risks.append(f"catchall code ending in {code[-4:]}")
    elif len(code) >= 6 and code[4:6] == "90":
        risks.append(f"catchall subcode .90xx in {code}")

    # Trigger B — uncertainty phrases in reasoning
    combined = cls_reasoning.lower() + " " + ver_reasoning.lower()
    found = [m for m in UNCERTAINTY_MARKERS if m in combined]
    if found:
        risks.append(f"uncertainty markers: {', '.join(found[:3])}")

    return risks


def load_output_excel(path: str) -> list[dict]:
    """Load pipeline output. Returns list of row dicts."""
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for r in range(2, ws.max_row + 1):
        ship    = _str(ws.cell(r, C_SHIP).value)
        url     = _str(ws.cell(r, C_URL).value)
        name    = _str(ws.cell(r, C_NAME).value)
        code    = normalize_code(ws.cell(r, C_CODE).value)
        comment = _str(ws.cell(r, C_COMMENT).value)
        cls_r   = _str(ws.cell(r, C_CLASSIFIER).value)
        ver_r   = _str(ws.cell(r, C_VERIFIER).value)
        rows.append({
            "ship": ship, "url": url, "name": name,
            "code": code, "comment": comment,
            "cls_reasoning": cls_r, "ver_reasoning": ver_r,
            "_used": False, "_flagged": False,
        })
    wb.close()
    return rows


def load_igor_excel(path: str) -> list[dict]:
    """Load Igor's corrected file. Returns list of row dicts."""
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for r in range(2, ws.max_row + 1):
        ship = _str(ws.cell(r, C_SHIP).value)
        url  = _str(ws.cell(r, C_URL).value)
        name = _str(ws.cell(r, C_NAME).value)
        code = normalize_code(ws.cell(r, C_CODE).value)
        rows.append({"ship": ship, "url": url, "name": name, "code": code, "_used": False})
    wb.close()
    return rows


def match_rows(our_rows: list[dict], igor_rows: list[dict]) -> list[tuple]:
    """Match via (ship_id, url) group + color_size within group."""
    igor_by_key = defaultdict(list)
    for r in igor_rows:
        igor_by_key[(r["ship"], r["url"])].append(r)

    pairs = []
    for o in our_rows:
        candidates = igor_by_key.get((o["ship"], o["url"]), [])
        our_cs = _extract_color_size(o["name"])

        match = None
        for c in candidates:
            if not c["_used"] and _extract_color_size(c["name"]) == our_cs:
                match = c
                break
        if match is None:
            for c in candidates:
                if not c["_used"]:
                    match = c
                    break

        if match:
            match["_used"] = True
            pairs.append((o, match))

    return pairs


def main():
    if len(sys.argv) < 2:
        print("Usage: python simulate_risk_filter.py <output.xlsx> [igor_corrected.xlsx]")
        sys.exit(1)

    our_path  = sys.argv[1]
    igor_path = sys.argv[2] if len(sys.argv) >= 3 else None

    # ── Load pipeline output ──────────────────────────────────────────
    print(f"\nLoading pipeline output: {our_path}")
    our_rows = load_output_excel(our_path)

    total          = len(our_rows)
    verified_rows  = [r for r in our_rows if _is_verified(r["comment"])]
    conflict_rows  = [r for r in our_rows if not _is_verified(r["comment"])]
    verified_count = len(verified_rows)

    print(f"  Всего строк:           {total}")
    print(f"  VERIFIED (confirmed):  {verified_count}")
    print(f"  CONFLICT (needs rev):  {len(conflict_rows)}")

    if verified_count == 0:
        print("\n  DEBUG — первые 10 значений Комментарий ИИ:")
        for i, r in enumerate(our_rows[:10]):
            print(f"    row{i+2}: {r['comment'][:100]!r}")

    # ── Apply risk filter ─────────────────────────────────────────────
    protected  = 0
    downgraded = 0
    whitelist_counts = defaultdict(int)

    for r in verified_rows:
        code = r["code"]
        if code in KNOWN_GOOD_CATCHALL_CODES:
            protected += 1
            whitelist_counts[code] += 1
            continue
        risks = _apply_risk_logic(code, r["cls_reasoning"], r["ver_reasoning"])
        if risks:
            r["_flagged"] = True
            downgraded += 1

    remaining_green = verified_count - downgraded  # protected + truly-clean VERIFIED

    # ── Load and match Igor's file ────────────────────────────────────
    if not igor_path:
        print(f"\nПрименяю риск-фильтр:")
        print(f"  Всего VERIFIED:        {verified_count}")
        print(f"  В белом списке:        {protected}")
        print(f"  Перекрашено в YELLOW:  {downgraded}")
        print(f"  Осталось VERIFIED:     {verified_count - protected - downgraded}")
        print(f"\n{'='*55}\n")
        return

    print(f"\nLoading Igor's corrections: {igor_path}")
    igor_rows = load_igor_excel(igor_path)
    print(f"  Всего строк:           {len(igor_rows)}")

    print(f"\nMatching via (ship_id, url, color_size):")
    pairs = match_rows(our_rows, igor_rows)
    unmatched = total - len(pairs)
    print(f"  Сматчено пар:          {len(pairs)}")
    print(f"  Не сматчено:           {unmatched}")

    # ── Metrics ──────────────────────────────────────────────────────
    tp = fp = fn = 0
    total_igor_changed = 0

    fn_details = []          # (our_row, igor_code) for non-whitelist FNs
    whitelist_corrupt = []   # (our_row, igor_code) whitelist caught but Igor changed

    for our, igor in pairs:
        igor_changed   = bool(our["code"] and igor["code"] and our["code"] != igor["code"])
        filter_flagged = our["_flagged"]
        was_verified   = _is_verified(our["comment"])

        if igor_changed:
            total_igor_changed += 1

        if was_verified:
            in_whitelist = our["code"] in KNOWN_GOOD_CATCHALL_CODES

            if filter_flagged and igor_changed:
                tp += 1
            elif not filter_flagged and igor_changed:
                fn += 1
                if not in_whitelist:
                    fn_details.append((our, igor["code"]))
                if in_whitelist:
                    whitelist_corrupt.append((our, igor["code"]))
            elif filter_flagged and not igor_changed:
                fp += 1

    fg_before     = tp + fn
    fg_after      = fn
    fg_before_pct = f"{fg_before / verified_count * 100:.1f}%" if verified_count else "N/A"
    fg_after_pct  = f"{fg_after / remaining_green * 100:.1f}%" if remaining_green > 0 else "N/A"
    tp_pct        = f"{tp / fg_before * 100:.1f}%" if fg_before else "N/A"
    fn_pct        = f"{fn / fg_before * 100:.1f}%" if fg_before else "N/A"

    # ── Print main metrics ────────────────────────────────────────────
    print(f"\nПрименяю риск-фильтр:")
    print(f"  Всего VERIFIED:        {verified_count}")
    print(f"  В белом списке:        {protected}")
    print(f"  Перекрашено в YELLOW:  {downgraded}")
    print(f"  Осталось VERIFIED:     {verified_count - protected - downgraded}")

    print(f"\nСверка с правками Игоря:")
    print(f"  Всего правок Игоря (все строки):  {total_igor_changed}")
    print(f"  Из них в VERIFIED (ложнозелёные): {fg_before}")
    print()
    print(f"  True positives  (фильтр поймал ложнозелёные): {tp} / {fg_before} = {tp_pct}")
    print(f"  False negatives (фильтр пропустил):           {fn} / {fg_before} = {fn_pct}")
    print(f"  False positives (зря перекрасил):             {fp}")
    print()
    print(f"  Снижение ложнозелёных: {fg_before} → {fg_after} (с {fg_before_pct} до {fg_after_pct})")

    # ── Whitelist breakdown ───────────────────────────────────────────
    print(f"\n{'='*55}")
    print(f"=== Whitelist breakdown (защищено {protected} строк всего) ===")
    sorted_wl = sorted(whitelist_counts.items(), key=lambda x: -x[1])
    for code, cnt in sorted_wl:
        desc = WHITELIST_DESCRIPTIONS.get(code, "")
        desc_str = f"  ({desc})" if desc else ""
        print(f"  {code}:  {cnt}{desc_str}")
    if not sorted_wl:
        print("  (нет защищённых строк)")

    # ── Whitelist corrupt ─────────────────────────────────────────────
    print(f"\n{'='*55}")
    print(f"=== Whitelist собрал {len(whitelist_corrupt)} ложнозелёных (защищено зря) ===")
    for i, (row, igor_code) in enumerate(whitelist_corrupt, 1):
        desc = WHITELIST_DESCRIPTIONS.get(row["code"], row["code"])
        print(f"  [{i}] {row['name'][:60]}")
        print(f"       AI={row['code']} ({desc}) → IGOR={igor_code}")

    # ── False negatives detail ────────────────────────────────────────
    print(f"\n{'='*55}")
    fn_non_wl = len(fn_details)
    fn_wl     = fn - fn_non_wl
    print(f"=== False Negatives: {fn} пропущено ({fn_non_wl} не whitelist, {fn_wl} в whitelist) ===")
    for i, (row, igor_code) in enumerate(fn_details, 1):
        print(f"\n  [{i}] {row['name'][:70]}")
        print(f"       AI={row['code']} → IGOR={igor_code}")
        cls_short = (row["cls_reasoning"][:200] + "…") if len(row["cls_reasoning"]) > 200 else row["cls_reasoning"]
        ver_short = (row["ver_reasoning"][:200] + "…") if len(row["ver_reasoning"]) > 200 else row["ver_reasoning"]
        print(f"       [Cls] {cls_short}")
        print(f"       [Ver] {ver_short}")

    print(f"\n{'='*55}\n")


if __name__ == "__main__":
    main()
