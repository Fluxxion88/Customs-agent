"""Analyze shadow-run results vs Igor's corrections. No LLM calls.

Usage:
  python3 phase2_shadow_analyze.py \\
    --shadow shadow_results.json \\
    --igor-file "outputs/test/classified_3270965e_....xlsx" \\
    --our-file  "outputs/test/run_1_3270965e_....xlsx"
"""

import argparse
import json
import math
import sys
from collections import defaultdict

import openpyxl

# ── Excel columns (1-indexed) ─────────────────────────────────────────
C_SHIP    = 1
C_URL     = 19
C_NAME    = 20
C_CODE    = 21
C_COMMENT = 39


def _str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def _normalize_code(code) -> str:
    if code is None:
        return ""
    if isinstance(code, float):
        if math.isnan(code):
            return ""
        return str(int(code))
    s = str(code).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s


def _is_verified(comment: str) -> bool:
    return "confirmed" in comment.lower()


def _extract_color_size(name: str) -> str:
    if "," not in name:
        return name.lower().strip()
    parts = [p.strip().lower() for p in name.split(",")]
    return ",".join(parts[-2:]) if len(parts) >= 2 else parts[-1]


# ── Loaders ───────────────────────────────────────────────────────────

def load_our_excel(path: str) -> list[dict]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for i, r in enumerate(range(2, ws.max_row + 1)):
        rows.append({
            "row_num": i,          # 0-based index — matches "idx" in shadow_results
            "ship":    _str(ws.cell(r, C_SHIP).value),
            "url":     _str(ws.cell(r, C_URL).value),
            "name":    _str(ws.cell(r, C_NAME).value),
            "code":    _normalize_code(ws.cell(r, C_CODE).value),
            "comment": _str(ws.cell(r, C_COMMENT).value),
            "_used":   False,
        })
    wb.close()
    return rows


def load_igor_excel(path: str) -> list[dict]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for r in range(2, ws.max_row + 1):
        rows.append({
            "ship":  _str(ws.cell(r, C_SHIP).value),
            "url":   _str(ws.cell(r, C_URL).value),
            "name":  _str(ws.cell(r, C_NAME).value),
            "code":  _normalize_code(ws.cell(r, C_CODE).value),
            "_used": False,
        })
    wb.close()
    return rows


# ── Matching (same logic as simulate_risk_filter.py) ─────────────────

def match_rows(our_rows: list[dict], igor_rows: list[dict]) -> list[tuple]:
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


# ── Main ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shadow",    required=True, help="shadow_results.json from phase2_shadow_run.py")
    parser.add_argument("--igor-file", required=True, help="Excel with Igor's corrections")
    parser.add_argument("--our-file",  required=True, help="Pipeline output Excel")
    args = parser.parse_args()

    # ── Load shadow results ──
    print(f"\nLoading shadow results: {args.shadow}")
    with open(args.shadow, "r", encoding="utf-8") as f:
        shadow = json.load(f)
    shadow_results = shadow.get("results", [])
    shadow_by_idx  = {r["idx"]: r for r in shadow_results}
    print(f"  Sonnet ran on: {len(shadow_results)} items")
    print(f"  Total cost:    ${shadow.get('total_cost_usd', '?')}")
    print(f"  Code base:     {shadow.get('code_base', '?')}")

    # ── Load Excels ──
    print(f"\nLoading pipeline output: {args.our_file}")
    our_rows = load_our_excel(args.our_file)
    print(f"  Total rows: {len(our_rows)}")

    print(f"\nLoading Igor's corrections: {args.igor_file}")
    igor_rows = load_igor_excel(args.igor_file)
    print(f"  Total rows: {len(igor_rows)}")

    # ── Match ──
    print("\nMatching via (ship_id, url, color_size):")
    pairs = match_rows(our_rows, igor_rows)
    print(f"  Matched pairs:  {len(pairs)}")
    print(f"  Unmatched:      {len(our_rows) - len(pairs)}")

    # ── Classify each matched pair ──
    verified_correct     = []   # VERIFIED, Igor did NOT change → truly green
    verified_false_green = []   # VERIFIED, Igor DID change → ложнозелёные

    for our, igor in pairs:
        if not _is_verified(our["comment"]):
            continue
        igor_changed = bool(our["code"] and igor["code"] and our["code"] != igor["code"])
        # Direct idx lookup: row_num in our_excel == idx assigned in phase2_shadow_run.py
        s_result = shadow_by_idx.get(our["row_num"], {})

        entry = {
            "our_code":   our["code"],
            "igor_code":  igor["code"],
            "igor_changed": igor_changed,
            "sonnet_code":     s_result.get("sonnet_code", ""),
            "sonnet_agree":    s_result.get("sonnet_agree", None),
            "sonnet_conf":     s_result.get("sonnet_confidence", ""),
            "sonnet_reasoning": s_result.get("sonnet_reasoning", ""),
            "has_shadow":  bool(s_result),
        }

        if igor_changed:
            verified_false_green.append(entry)
        else:
            verified_correct.append(entry)

    n_correct     = len(verified_correct)
    n_false_green = len(verified_false_green)
    n_verified    = n_correct + n_false_green
    n_shadow      = sum(1 for e in verified_correct + verified_false_green if e["has_shadow"])

    print(f"\n{'='*55}")
    print(f"=== Phase 2 Shadow Analysis ===")
    print(f"{'='*55}")
    print(f"Sonnet прогнан на:                       {len(shadow_results)}")
    print(f"Сматчено с Игорем VERIFIED строк:        {n_verified}")
    print(f"  Правильные (Игорь не правил):          {n_correct}")
    print(f"  Ложнозелёные (Игорь правил):           {n_false_green}")
    print(f"  Из них покрыто shadow-run'ом:          {n_shadow}")

    # ── Metrics on correct greens ──
    print(f"\n{'='*55}")
    print(f"=== Sonnet поведение на ПРАВИЛЬНЫХ зелёных ({n_correct}) ===")

    c_agree   = 0
    c_diff    = 0
    c_diff_igor = 0  # предложил другой код AND совпал с Игорем (Igor did NOT change this row, so c_diff_igor always 0 here)
    for e in verified_correct:
        if not e["has_shadow"]:
            continue
        if e["sonnet_agree"]:
            c_agree += 1
        else:
            c_diff += 1
            # Igor didn't change this row, so any Sonnet change is a false alarm
    c_shadow = sum(1 for e in verified_correct if e["has_shadow"])

    pct = lambda n, d: f"{n/d*100:.1f}%" if d else "N/A"

    print(f"  С shadow данными:                      {c_shadow}")
    print(f"  Согласился (agree=true):               {c_agree}  ({pct(c_agree, c_shadow)})")
    print(f"  Предложил другой код:                  {c_diff}  ({pct(c_diff, c_shadow)})  ← ложные тревоги (FP)")

    # ── Metrics on false greens ──
    print(f"\n{'='*55}")
    print(f"=== Sonnet поведение на ЛОЖНОЗЕЛЁНЫХ ({n_false_green}) ===")

    fg_shadow  = sum(1 for e in verified_false_green if e["has_shadow"])
    fg_agree   = 0  # согласился с AI-кодом (ошибочным)
    fg_disagree = 0  # предложил другой код
    fg_match_igor = 0  # предложил другой код AND он совпал с Игорем (поймал ошибку)
    fg_miss    = 0  # предложил другой код но НЕ совпал с Игорем

    for e in verified_false_green:
        if not e["has_shadow"]:
            continue
        if e["sonnet_agree"]:
            fg_agree += 1
        else:
            fg_disagree += 1
            if e["sonnet_code"] and e["igor_code"] and e["sonnet_code"] == e["igor_code"]:
                fg_match_igor += 1
            else:
                fg_miss += 1

    print(f"  С shadow данными:                      {fg_shadow}")
    print(f"  Согласился с AI кодом (ошибка):        {fg_agree}  ({pct(fg_agree, fg_shadow)})  ← плохо")
    print(f"  Предложил другой код:                  {fg_disagree}  ({pct(fg_disagree, fg_shadow)})")
    print(f"    из них совпало с Игорем (TP):        {fg_match_igor}  ← Sonnet поймал ошибку")
    print(f"    из них НЕ совпало (видит проблему):  {fg_miss}")

    # ── Go/No-Go ──
    print(f"\n{'='*55}")
    print(f"=== Решение Go / No-Go по расширению Phase 4.5 ===")

    # Sonnet accuracy on false greens = how often it caught Igor's correction
    acc_false_green = fg_match_igor / fg_shadow if fg_shadow else 0
    # Sonnet accuracy on correct greens = how often it agreed (didn't break correct ones)
    acc_correct     = c_agree / c_shadow if c_shadow else 0

    THRESH_FG  = 0.70  # must catch ≥70% of false greens
    THRESH_COR = 0.95  # must not disturb >5% of correct greens

    print(f"  Sonnet accuracy на ложнозелёных:  {fg_match_igor}/{fg_shadow} = {acc_false_green*100:.1f}%  (порог: ≥70%)")
    print(f"  Sonnet accuracy на правильных:    {c_agree}/{c_shadow} = {acc_correct*100:.1f}%  (порог: ≥95%)")

    go = acc_false_green >= THRESH_FG and acc_correct >= THRESH_COR
    verdict = "✅ GO" if go else "❌ NO-GO"
    print(f"\n  Вердикт: {verdict}")

    if go:
        extra_tp = fg_match_igor
        extra_fp = c_diff
        print(f"\n  Если расширим триггер на ВСЕ VERIFIED:")
        print(f"    +{extra_tp} поймает ложнозелёных (TP)")
        print(f"    −{extra_fp} испортит правильных (FP)")
        net = extra_tp - extra_fp
        sign = "+" if net >= 0 else ""
        print(f"    Чистый эффект: {sign}{net} к точности")
    else:
        reasons = []
        if acc_false_green < THRESH_FG:
            reasons.append(f"Sonnet ловит только {acc_false_green*100:.0f}% ложнозелёных (нужно ≥70%)")
        if acc_correct < THRESH_COR:
            reasons.append(f"Sonnet нарушает {(1-acc_correct)*100:.0f}% правильных (порог <5%)")
        for r in reasons:
            print(f"  Причина: {r}")

    # Rough extra cost estimate
    avg_cost_per_item = shadow.get("total_cost_usd", 0) / max(len(shadow_results), 1)
    full_cost = avg_cost_per_item * n_verified
    print(f"\n  Доп. стоимость Sonnet (оценка): ~${full_cost:.2f} за прогон на {n_verified} VERIFIED строк")
    print(f"\n{'='*55}\n")


if __name__ == "__main__":
    main()
