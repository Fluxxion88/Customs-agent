#!/usr/bin/env python3
"""
build_eu_benchmark.py — отбор датасета для оффлайн-сравнения LLM на простановке кодов EU.
READ-ONLY (только SELECT). Служебный скрипт штурмана, НЕ в проде.

ЗАПУСК:
    DATABASE_URL="<PROD_PUBLIC_URL>" python3 build_eu_benchmark.py
    опции: --target 350 --min-problem 25 --min-fg 40 --mature-each 10 --seed 42
           --out benchmark_dataset_eu.json

ОТБОР: code_base='eu', уникальные товары (1 на item_id), у которых есть финальный igor_code
(берётся ПОСЛЕДНЯЯ корректировка по corrected_at), и заполнены признаки (phase3_data непустой
И site_summary присутствует). Строки без признаков пропускаются и считаются.

СТРАТИФИКАЦИЯ: гарантирует >=40 ложнозелёных (agent_color green/verified И was_changed),
>=25 на каждую проблемную группу (6104/6202/6204/6110/6206), ~10 на зрелые
(6404/6109/6111/7117/6403/6209/3303/3304), остаток добирается разнообразно (round-robin
по группам). Группа = первые 4 цифры igor_code.
"""
import os, json, argparse, random, re
from collections import defaultdict, Counter
from datetime import datetime, date
from sqlalchemy import create_engine, text, bindparam

PROBLEM = ["6104","6202","6204","6110","6206"]
MATURE  = ["6404","6109","6111","7117","6403","6209","3303","3304"]
GREEN   = ("green","verified")

FINAL_CORR_CTE = """
WITH final_corr AS (
  SELECT DISTINCT ON (item_id)
         item_id, igor_code, was_changed, corrected_at
  FROM corrections
  WHERE igor_code IS NOT NULL AND btrim(igor_code) <> ''
  ORDER BY item_id, corrected_at DESC NULLS LAST, id DESC
)
"""

def grp4(code):
    d = re.sub(r"\D", "", code or "")
    return d[:4] if len(d) >= 4 else (d or "????")

def jdefault(o):
    if isinstance(o, (datetime, date)): return o.isoformat()
    return str(o)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=350)
    ap.add_argument("--min-problem", type=int, default=25)
    ap.add_argument("--min-fg", type=int, default=40)
    ap.add_argument("--mature-each", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="benchmark_dataset_eu.json")
    a = ap.parse_args()
    random.seed(a.seed)

    db = os.environ.get("DATABASE_URL", "")
    assert db, "Нужен DATABASE_URL (прод public url)"
    eng = create_engine(db)
    conn = eng.connect()

    # --- PASS 1: лёгкий — флаги для отбора ---
    p1 = text(FINAL_CORR_CTE + """
      SELECT i.id AS item_id, fc.igor_code AS igor_code, i.agent_color AS agent_color,
             COALESCE(fc.was_changed,false) AS was_changed,
             (i.phase3_data IS NOT NULL AND i.phase3_data::text NOT IN ('{}','[]','null','""')) AS has_p3,
             (i.site_summary IS NOT NULL AND length(btrim(i.site_summary))>0) AS has_sum
      FROM items i
      JOIN final_corr fc ON fc.item_id = i.id
      JOIN runs r        ON r.id = i.run_id
      WHERE r.code_base = 'eu'
    """)
    rows = conn.execute(p1).mappings().all()

    eligible, skipped = [], 0
    for r in rows:
        if r["has_p3"] and r["has_sum"]:
            eligible.append({
                "item_id": r["item_id"], "grp": grp4(r["igor_code"]),
                "color": (r["agent_color"] or "").lower(), "changed": bool(r["was_changed"]),
            })
        else:
            skipped += 1

    by_group = defaultdict(list)
    for r in eligible: by_group[r["grp"]].append(r)
    for g in by_group: random.shuffle(by_group[g])
    fg_pool = [r for r in eligible if r["color"] in GREEN and r["changed"]]
    random.shuffle(fg_pool)

    selected, sel = [], set()
    def add(it):
        if it not in sel: sel.add(it); selected.append(it)
    def have_in(g): return sum(1 for r in by_group.get(g,[]) if r["item_id"] in sel)

    # A: ложнозелёные (>=min_fg, берём с запасом до min_fg+10)
    for r in fg_pool[:a.min_fg + 10]: add(r["item_id"])
    # B: проблемные группы до min_problem
    for g in PROBLEM:
        for r in by_group.get(g, []):
            if have_in(g) >= a.min_problem: break
            add(r["item_id"])
    # C: зрелые группы до mature_each
    for g in MATURE:
        for r in by_group.get(g, []):
            if have_in(g) >= a.mature_each: break
            add(r["item_id"])
    # D: добор до target — НАИМЕНЕЕ представленные группы первыми (максимум разнообразия по главам)
    idx = {g: 0 for g in by_group}
    def next_unsel(g):
        lst = by_group[g]
        while idx[g] < len(lst):
            it = lst[idx[g]]["item_id"]; idx[g] += 1
            if it not in sel: return it
        return None
    while len(sel) < a.target:
        # группы, где ещё есть неотобранные, отсортированы по текущему размеру в наборе (возр.)
        avail = [g for g in by_group if idx[g] < len(by_group[g])]
        avail = [g for g in avail if any(r["item_id"] not in sel for r in by_group[g])]
        if not avail: break
        avail.sort(key=lambda g: (have_in(g), -len(by_group[g])))
        it = next_unsel(avail[0])
        if it is None:  # на всякий случай
            continue
        add(it)

    # --- PASS 2: полные поля для отобранных ---
    p2 = text(FINAL_CORR_CTE + """
      SELECT i.id AS item_id, i.run_id AS run_id, r.code_base AS code_base,
             r.prompt_version AS prompt_version,
             i.product_name, i.product_brand, i.product_attrs, i.site_url, i.site_summary,
             i.phase3_data, i.phase4_data, i.phase45_used, i.phase45_data, i.raw_data,
             i.agent_code, i.agent_confidence, i.agent_color,
             fc.igor_code, fc.was_changed, fc.corrected_at
      FROM items i
      JOIN final_corr fc ON fc.item_id = i.id
      JOIN runs r        ON r.id = i.run_id
      WHERE i.id IN :ids
    """).bindparams(bindparam("ids", expanding=True))
    full = conn.execute(p2, {"ids": selected or [-1]}).mappings().all()

    out = []
    for r in full:
        d = dict(r)
        d["group"] = grp4(d["igor_code"])
        d["was_changed"] = bool(d["was_changed"])
        d["phase45_used"] = bool(d["phase45_used"])
        out.append(d)
    # порядок как в selected (стабильно)
    pos = {it: k for k, it in enumerate(selected)}
    out.sort(key=lambda d: pos.get(d["item_id"], 1e9))

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2, default=jdefault)

    # --- СВОДКА ---
    gc = Counter(d["group"] for d in out)
    fg = sum(1 for d in out if (d["agent_color"] or "").lower() in GREEN and d["was_changed"])
    print(f"\n==== ДАТАСЕТ СОБРАН: {a.out} ====")
    print(f"всего строк:        {len(out)}")
    print(f"ложнозелёных в наборе: {fg}  (требование: >= {a.min_fg})" + ("  ⚠️ НЕДОБОР" if fg < a.min_fg else "  ✅"))
    print(f"пропущено (пустые признаки): {skipped}")
    print(f"всего eligible в базе: {len(eligible)}")
    print("\nпроблемные группы (треб. >= %d):" % a.min_problem)
    for g in PROBLEM:
        n = gc.get(g, 0); print(f"  {g}: {n}" + ("  ⚠️ НЕДОБОР (в базе {})".format(len(by_group.get(g,[]))) if n < a.min_problem else "  ✅"))
    print("\nзрелые группы (цель ~%d):" % a.mature_each)
    for g in MATURE:
        print(f"  {g}: {gc.get(g,0)}  (в базе {len(by_group.get(g,[]))})")
    print(f"\nвсего групп в наборе: {len(gc)}")
    print("полная разбивка по группам:")
    for g, n in gc.most_common():
        tag = " [проблемная]" if g in PROBLEM else (" [зрелая]" if g in MATURE else "")
        print(f"  {g}: {n}{tag}")
    conn.close()

if __name__ == "__main__":
    main()
