#!/usr/bin/env python3
"""Analyze final pipeline run results vs Igor's corrections and baseline.

No LLM calls — pure Excel comparison.

Usage:
    python3 final_run_analyze.py \\
        --our-output    "outputs/test/final_run_v5.xlsx" \\
        --igor-file     "outputs/test/classified_3270965e_Реестр_кодирован_30_04_3.xlsx" \\
        --baseline-output "outputs/test/run_1_3270965e__Реестр кодирован на проверку 30.04 (3).xlsx"
"""

import argparse
import math
from collections import defaultdict

import openpyxl

# ── Excel column indices (1-indexed) ─────────────────────────────────────────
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


def _extract_color_size(name: str) -> str:
    if "," not in name:
        return name.lower().strip()
    parts = [p.strip().lower() for p in name.split(",")]
    return ",".join(parts[-2:]) if len(parts) >= 2 else parts[-1]


def _is_verified(comment: str) -> bool:
    return "confirmed" in comment.lower()


def _chapter(code: str) -> str:
    return code[:4] if len(code) >= 4 else code


# ── Target clusters — same as mini_test_phase5 ───────────────────────────────
CLUSTERS = {
    "БАДы":             lambda code, name: code == "2106909803",
    "Парфюм-духи":      lambda code, name: code == "3303001000" or code == "3303009000",
    "Гели для ногтей":  lambda code, name: code == "3304300000",
    "Сумки текстиль":   lambda code, name: code in ("4202229000", "4202390000"),
    "Поло":             lambda code, name: code in ("6109100000", "6109902000", "6110309900"),
    "Костюмы":          lambda code, name: code in ("6204130000", "6204339000", "6204199000", "6204399000"),
    "Спорткостюм":      lambda code, name: code in ("6112120000", "6112190000"),
}

IGOR_TARGET = {
    "БАДы":            "2106909803",
    "Парфюм-духи":     "3303001000",
    "Гели для ногтей": "3304300000",
    "Сумки текстиль":  "4202229000",
    "Поло":            "6109100000",
    "Костюмы":         "6204130000",
    "Спорткостюм":     "6112120000",
}


# ── Loaders ───────────────────────────────────────────────────────────────────

def _load_excel(path: str, has_comment: bool = True) -> list[dict]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for i, r in enumerate(range(2, ws.max_row + 1)):
        comment = _str(ws.cell(r, C_COMMENT).value) if has_comment else ""
        rows.append({
            "row_num": i,
            "ship":    _str(ws.cell(r, C_SHIP).value),
            "url":     _str(ws.cell(r, C_URL).value),
            "name":    _str(ws.cell(r, C_NAME).value),
            "code":    _normalize_code(ws.cell(r, C_CODE).value),
            "comment": comment,
            "_used":   False,
        })
    wb.close()
    return rows


def _match(our_rows: list[dict], igor_rows: list[dict]) -> list[tuple]:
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


def _pct(n: int, d: int) -> str:
    return f"{n / d * 100:.1f}%" if d else "N/A"


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare final run to Igor's corrections and baseline. No LLM calls."
    )
    parser.add_argument("--our-output",       required=True, help="Final run output Excel")
    parser.add_argument("--igor-file",        required=True, help="Igor's corrections Excel")
    parser.add_argument("--baseline-output",  required=True, help="Baseline run Excel (pre-fix)")
    args = parser.parse_args()

    print(f"\nLoading files...")
    our_rows  = _load_excel(args.our_output)
    igor_rows = _load_excel(args.igor_file,       has_comment=False)
    base_rows = _load_excel(args.baseline_output)
    print(f"  New run:  {len(our_rows)} rows — {args.our_output}")
    print(f"  Igor:     {len(igor_rows)} rows — {args.igor_file}")
    print(f"  Baseline: {len(base_rows)} rows — {args.baseline_output}")

    # ── Match ──────────────────────────────────────────────────────────────────
    our_igor_pairs  = _match(our_rows,  igor_rows)
    base_igor_pairs = _match(base_rows, [dict(r) for r in igor_rows])  # fresh _used flags

    n_matched_new  = len(our_igor_pairs)
    n_matched_base = len(base_igor_pairs)
    total = len(our_rows)
    print(f"\nMatched (new vs Igor):      {n_matched_new}/{total}")
    print(f"Matched (baseline vs Igor): {n_matched_base}/{total}")

    # ── Accuracy ──────────────────────────────────────────────────────────────
    new_correct  = sum(1 for o, ig in our_igor_pairs  if o["code"] == ig["code"] and ig["code"])
    base_correct = sum(1 for o, ig in base_igor_pairs if o["code"] == ig["code"] and ig["code"])

    new_acc  = new_correct  / n_matched_new  if n_matched_new  else 0
    base_acc = base_correct / n_matched_base if n_matched_base else 0
    delta_acc = new_acc - base_acc

    # ── Per-chapter accuracy ───────────────────────────────────────────────────
    chapter_new  = defaultdict(lambda: [0, 0])  # chapter → [correct, total]
    chapter_base = defaultdict(lambda: [0, 0])

    for o, ig in our_igor_pairs:
        if not ig["code"]:
            continue
        ch = _chapter(ig["code"])
        chapter_new[ch][1] += 1
        if o["code"] == ig["code"]:
            chapter_new[ch][0] += 1

    for o, ig in base_igor_pairs:
        if not ig["code"]:
            continue
        ch = _chapter(ig["code"])
        chapter_base[ch][1] += 1
        if o["code"] == ig["code"]:
            chapter_base[ch][0] += 1

    top_chapters = sorted(chapter_new.keys(), key=lambda c: chapter_new[c][1], reverse=True)[:10]

    # ── Cluster accuracy ───────────────────────────────────────────────────────
    cluster_results = defaultdict(lambda: {"new": 0, "base": 0, "total_igor": 0})

    for o, ig in our_igor_pairs:
        if not ig["code"]:
            continue
        for cname, match_fn in CLUSTERS.items():
            if match_fn(ig["code"], ig["name"]):
                cluster_results[cname]["total_igor"] += 1
                target = IGOR_TARGET.get(cname, ig["code"])
                if o["code"] == target:
                    cluster_results[cname]["new"] += 1

    for o, ig in base_igor_pairs:
        if not ig["code"]:
            continue
        for cname, match_fn in CLUSTERS.items():
            if match_fn(ig["code"], ig["name"]):
                target = IGOR_TARGET.get(cname, ig["code"])
                if o["code"] == target:
                    cluster_results[cname]["base"] += 1

    # ── False greens (VERIFIED but Igor corrected) ─────────────────────────────
    new_fg  = sum(1 for o, ig in our_igor_pairs  if _is_verified(o["comment"]) and o["code"] != ig["code"] and ig["code"])
    base_fg = sum(1 for o, ig in base_igor_pairs if _is_verified(o["comment"]) and o["code"] != ig["code"] and ig["code"])
    new_verified  = sum(1 for o, _ in our_igor_pairs  if _is_verified(o["comment"]))
    base_verified = sum(1 for o, _ in base_igor_pairs if _is_verified(o["comment"]))

    # ── Regressions and improvements ──────────────────────────────────────────
    # Build lookup for base by composite key
    base_by_key = {}
    for o, ig in base_igor_pairs:
        key = (o["ship"], o["url"], _extract_color_size(o["name"]))
        base_by_key[key] = {"base_code": o["code"], "igor_code": ig["code"]}

    regressions  = []  # base correct, new wrong
    improvements = []  # base wrong,   new correct

    for o, ig in our_igor_pairs:
        if not ig["code"]:
            continue
        key = (o["ship"], o["url"], _extract_color_size(o["name"]))
        bentry = base_by_key.get(key)
        if bentry is None:
            continue
        base_ok = bentry["base_code"] == ig["code"]
        new_ok  = o["code"] == ig["code"]
        ch = _chapter(ig["code"])
        if base_ok and not new_ok:
            regressions.append({
                "ship": o["ship"], "name": o["name"], "chapter": ch,
                "base_code": bentry["base_code"], "new_code": o["code"], "igor_code": ig["code"],
            })
        elif not base_ok and new_ok:
            improvements.append({
                "ship": o["ship"], "name": o["name"], "chapter": ch,
                "base_code": bentry["base_code"], "new_code": o["code"], "igor_code": ig["code"],
            })

    # ── Print report ───────────────────────────────────────────────────────────
    SEP = "=" * 64
    print(f"\n{SEP}")
    print(f"=== Финальный отчёт ===")
    print(f"{SEP}")
    print(f"Файлы:")
    print(f"  Новый прогон: {args.our_output} ({len(our_rows)} строк)")
    print(f"  Игорь:        {args.igor_file} ({len(igor_rows)} строк)")
    print(f"  Baseline:     {args.baseline_output} ({len(base_rows)} строк)")
    print(f"\nСматчено: {n_matched_new} / {total}")

    print(f"\n{SEP}")
    print(f"=== Точность ===")
    print(f"Baseline:  {_pct(base_correct, n_matched_base)} ({base_correct} / {n_matched_base})")
    print(f"Новая:     {_pct(new_correct,  n_matched_new)}  ({new_correct}  / {n_matched_new})")
    sign = "+" if delta_acc >= 0 else ""
    print(f"Δ:         {sign}{delta_acc * 100:.1f} п.п.")

    print(f"\n{SEP}")
    print(f"=== Точность по главам (топ-10 по объёму) ===")
    print(f"{'Глава':<8} {'Baseline':>10} {'Новая':>10} {'Δ':>8} {'Объём':>7}")
    print(f"{'-'*8} {'-'*10} {'-'*10} {'-'*8} {'-'*7}")
    for ch in top_chapters:
        bc, bt = chapter_base[ch]
        nc, nt = chapter_new[ch]
        b_pct = bc / bt * 100 if bt else 0
        n_pct = nc / nt * 100 if nt else 0
        d = n_pct - b_pct
        sign = "+" if d >= 0 else ""
        print(f"{ch:<8} {b_pct:>9.1f}% {n_pct:>9.1f}% {sign}{d:>6.1f}% {nt:>7}")

    print(f"\n{SEP}")
    print(f"=== Кластерные правки Игоря ===")
    print(f"{'Кластер':<22} {'Base':>8} {'New':>8} {'Total':>7} {'Δ':>6}")
    print(f"{'-'*22} {'-'*8} {'-'*8} {'-'*7} {'-'*6}")
    for cname in CLUSTERS:
        cr = cluster_results[cname]
        t  = cr["total_igor"]
        b  = cr["base"]
        n  = cr["new"]
        d  = n - b
        sign = "+" if d >= 0 else ""
        print(f"{cname:<22} {b:>4}/{t:<3} {n:>4}/{t:<3} {t:>7} {sign}{d:>5}")

    print(f"\n{SEP}")
    print(f"=== Ложнозелёные (VERIFIED, Игорь правил) ===")
    print(f"Baseline:  {base_fg} из {base_verified} VERIFIED  ({_pct(base_fg, base_verified)})")
    print(f"Новый:     {new_fg}  из {new_verified}  VERIFIED  ({_pct(new_fg, new_verified)})")
    if new_verified and base_verified:
        delta_fg = new_fg / new_verified - base_fg / base_verified
        sign = "+" if delta_fg >= 0 else ""
        print(f"Δ:         {sign}{delta_fg * 100:.1f} п.п.")

    print(f"\n{SEP}")
    print(f"=== Регрессии (baseline=✓, новый=✗): {len(regressions)} строк ===")
    for r in regressions[:10]:
        print(f"  [{r['chapter']}] {r['name'][:55]}")
        print(f"    baseline={r['base_code']}  new={r['new_code']}  igor={r['igor_code']}")

    print(f"\n{SEP}")
    print(f"=== Улучшения (baseline=✗, новый=✓): {len(improvements)} строк ===")
    for r in improvements[:10]:
        print(f"  [{r['chapter']}] {r['name'][:55]}")
        print(f"    baseline={r['base_code']}  new={r['new_code']}  igor={r['igor_code']}")

    print(f"\n{SEP}")
    print(f"=== Сводка ===")
    print(f"Точность:        {_pct(base_correct, n_matched_base)} → {_pct(new_correct, n_matched_new)} (Δ{'+' if delta_acc >= 0 else ''}{delta_acc * 100:.1f} п.п.)")
    if new_verified and base_verified:
        fg_base_pct = base_fg / base_verified * 100
        fg_new_pct  = new_fg  / new_verified  * 100
        fg_delta    = fg_new_pct - fg_base_pct
        print(f"Ложнозелёные:    {fg_base_pct:.1f}% → {fg_new_pct:.1f}% (Δ{'+' if fg_delta >= 0 else ''}{fg_delta:.1f} п.п.)")
    print(f"Регрессии:       {len(regressions)}")
    print(f"Улучшения:       {len(improvements)}")
    print(f"{SEP}\n")


if __name__ == "__main__":
    main()
