#!/usr/bin/env python3
"""
build_eu_control.py — КОНТРОЛЬНЫЙ ПУЛ подтверждённо-ВЕРНЫХ EU-товаров (метрика сохранения
зелёных). READ-ONLY. Дополняет benchmark_dataset_eu.json (исключает его item_id).

ЗАПУСК:
    DATABASE_URL="<PROD_PUBLIC_URL>" python3 build_eu_control.py \
        --exclude benchmark_dataset_eu.json --target 120 --out benchmark_control_eu.json

ОТБОР (code_base='eu', уникальные item_id, НЕ из --exclude, признаки заполнены):
  T1 («реально was_changed=false»): последняя корректировка подтверждает код агента
     (was_changed=false) → igor_code == agent_code.
  T2 («добрано иначе»): товары проверенных прогонов (прогон с >=1 правкой), которых Игорь
     не трогал (нет записей корректировок) → подтверждены по умолчанию; igor_code := agent_code.
ПРИОРИТЕТ: зелёные вперёд; явные T1 раньше неявных T2; внутри — наименее представленные
группы вперёд (широкое покрытие глав). Группа = первые 4 цифры igor_code.
"""
import os, json, argparse, random, re
from collections import defaultdict, Counter
from datetime import datetime, date
from sqlalchemy import create_engine, text, bindparam

CTE = """
WITH final_corr AS (
  SELECT DISTINCT ON (item_id) item_id, igor_code, was_changed, corrected_at
  FROM corrections WHERE igor_code IS NOT NULL AND btrim(igor_code) <> ''
  ORDER BY item_id, corrected_at DESC NULLS LAST, id DESC
),
reviewed_runs AS (SELECT DISTINCT run_id FROM corrections WHERE run_id IS NOT NULL)
"""

def grp4(c):
    d = re.sub(r"\D", "", c or ""); return d[:4] if len(d) >= 4 else (d or "????")
def jdefault(o):
    if isinstance(o, (datetime, date)): return o.isoformat()
    return str(o)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", default="benchmark_dataset_eu.json")
    ap.add_argument("--target", type=int, default=120)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="benchmark_control_eu.json")
    a = ap.parse_args()
    random.seed(a.seed)

    excl = set()
    if a.exclude and os.path.exists(a.exclude):
        excl = {r["item_id"] for r in json.load(open(a.exclude, encoding="utf-8"))}
        print(f"исключаю {len(excl)} item_id из {a.exclude}")
    else:
        print(f"⚠️ {a.exclude} не найден — пересечения с основной выгрузкой НЕ исключаются!")

    db = os.environ.get("DATABASE_URL", ""); assert db, "Нужен DATABASE_URL"
    conn = create_engine(db).connect()
    P3  = "(i.phase3_data IS NOT NULL AND i.phase3_data::text NOT IN ('{}','[]','null','\"\"'))"
    SUM = "(i.site_summary IS NOT NULL AND length(btrim(i.site_summary))>0)"

    # PASS 1 — флаги
    t1 = conn.execute(text(CTE + f"""
      SELECT i.id AS item_id, fc.igor_code AS code, i.agent_color AS color,
             {P3} AS has_p3, {SUM} AS has_sum
      FROM items i JOIN final_corr fc ON fc.item_id=i.id JOIN runs r ON r.id=i.run_id
      WHERE r.code_base='eu' AND fc.was_changed=false
    """)).mappings().all()
    t2 = conn.execute(text(CTE + f"""
      SELECT i.id AS item_id, i.agent_code AS code, i.agent_color AS color,
             {P3} AS has_p3, {SUM} AS has_sum
      FROM items i JOIN runs r ON r.id=i.run_id JOIN reviewed_runs rr ON rr.run_id=i.run_id
      WHERE r.code_base='eu' AND i.agent_code IS NOT NULL AND btrim(i.agent_code)<>''
        AND NOT EXISTS (SELECT 1 FROM corrections c WHERE c.item_id=i.id)
    """)).mappings().all()

    def prep(rows, tier):
        out, dropped = [], 0
        for r in rows:
            if r["item_id"] in excl: continue
            if not (r["has_p3"] and r["has_sum"]): dropped += 1; continue
            out.append({"item_id": r["item_id"], "tier": tier, "grp": grp4(r["code"]),
                        "green": (r["color"] or "").lower() == "green"})
        return out, dropped
    e1, d1 = prep(t1, "T1"); e2, d2 = prep(t2, "T2")
    seen, pool = set(), []
    for r in e1 + e2:
        if r["item_id"] in seen: continue
        seen.add(r["item_id"]); pool.append(r)
    meta = {r["item_id"]: r for r in pool}

    buckets = [
        [r for r in pool if r["tier"]=="T1" and r["green"]],
        [r for r in pool if r["tier"]=="T2" and r["green"]],
        [r for r in pool if r["tier"]=="T1" and not r["green"]],
        [r for r in pool if r["tier"]=="T2" and not r["green"]],
    ]
    for b in buckets: random.shuffle(b)

    sel, selected = set(), []
    gcount = Counter()
    def add(it):
        sel.add(it); selected.append(it); gcount[meta[it]["grp"]] += 1

    for b in buckets:
        if len(sel) >= a.target: break
        bygrp = defaultdict(list)
        for r in b:
            if r["item_id"] not in sel: bygrp[r["grp"]].append(r)
        idx = {g: 0 for g in bygrp}
        while len(sel) < a.target:
            avail = [g for g in bygrp if idx[g] < len(bygrp[g])]
            if not avail: break
            avail.sort(key=lambda g: (gcount[g], -len(bygrp[g])))  # наименее представленная глава вперёд
            g = avail[0]; add(bygrp[g][idx[g]]["item_id"]); idx[g] += 1

    # PASS 2 — полные поля
    full = conn.execute(text(CTE + """
      SELECT i.id AS item_id, i.run_id, r.code_base, r.prompt_version,
             i.product_name, i.product_brand, i.product_attrs, i.site_url, i.site_summary,
             i.phase3_data, i.phase4_data, i.phase45_used, i.phase45_data, i.raw_data,
             i.agent_code, i.agent_confidence, i.agent_color,
             fc.igor_code AS fc_igor, fc.corrected_at AS fc_at
      FROM items i JOIN runs r ON r.id=i.run_id
      LEFT JOIN final_corr fc ON fc.item_id=i.id
      WHERE i.id IN :ids
    """).bindparams(bindparam("ids", expanding=True)),
        {"ids": selected or [-1]}).mappings().all()

    out = []
    for r in full:
        d = dict(r)
        tier = meta[d["item_id"]]["tier"]
        # T1 → igor из корректировки; T2 → igor := agent (подтверждён по умолчанию)
        igor = d.pop("fc_igor"); at = d.pop("fc_at")
        d["igor_code"] = igor if (tier == "T1" and igor) else d["agent_code"]
        d["was_changed"] = False
        d["corrected_at"] = at if tier == "T1" else None
        d["confirm_type"] = "explicit_was_changed_false" if tier == "T1" else "implicit_unreviewed_in_reviewed_run"
        d["group"] = grp4(d["igor_code"])
        d["phase45_used"] = bool(d["phase45_used"])
        out.append(d)
    pos = {it: k for k, it in enumerate(selected)}
    out.sort(key=lambda d: pos.get(d["item_id"], 1e9))

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2, default=jdefault)

    # СВОДКА
    gc = Counter(d["group"] for d in out)
    n_t1 = sum(1 for d in out if d["confirm_type"].startswith("explicit"))
    n_t2 = len(out) - n_t1
    n_green = sum(1 for d in out if (d["agent_color"] or "").lower() == "green")
    print(f"\n==== КОНТРОЛЬНЫЙ ПУЛ СОБРАН: {a.out} ====")
    print(f"всего строк: {len(out)}  (цель {a.target})")
    print(f"  реально was_changed=false (T1, явное подтверждение): {n_t1}")
    print(f"  добрано иначе (T2, не тронуты в проверенном прогоне): {n_t2}")
    print(f"  из них зелёных (agent_color=green): {n_green}")
    print(f"пул-кандидатов после исключения/фильтра: T1={len(e1)} (отброшено по признакам {d1}), "
          f"T2={len(e2)} (отброшено {d2})")
    print(f"\nразбивка по группам ({len(gc)} групп):")
    for g, n in gc.most_common(): print(f"  {g}: {n}")
    conn.close()

if __name__ == "__main__":
    main()
