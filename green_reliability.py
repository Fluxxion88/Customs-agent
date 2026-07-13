#!/usr/bin/env python3
"""
green_reliability.py — НИЖНЯЯ ГРАНИЦА ДОВЕРИЯ К ЗЕЛЁНОМУ по товарным группам (Wilson 95%).
READ-ONLY (только SELECT). Служебный скрипт штурмана, НЕ в проде.

ЗАПУСК:
    DATABASE_URL="<PROD_PUBLIC_URL>" python3 green_reliability.py
    опции: --code-base eu|ru|all (по умолч. all, раздельно) | --min-n N (порог, 30) | --level 4|2

ЗНАМЕНАТЕЛЬ (важно): «проверенный прогон» = прогон, где есть хотя бы одна правка Игоря.
Берём ВСЕ зелёные товары таких прогонов (из items), а не только те, у кого есть запись о правке —
иначе в выборку попадут одни ложнозелёные. Это тот же знаменатель, что в основной метрике точности.
Ограничение: прогоны, где Игорь проверил и НЕ изменил ничего, в данных неотличимы от непроверенных,
поэтому реальная надёжность может быть чуть ВЫШЕ показанной (оценка консервативная).
"""
import os, math, argparse
from collections import defaultdict
from sqlalchemy import create_engine, text

def wilson_lower(s, n, z=1.96):
    if n == 0: return 0.0
    p = s / n
    denom = 1.0 + z*z/n
    centre = p + z*z/(2*n)
    margin = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n))
    return max(0.0, (centre - margin) / denom)

def verdict(n, lb, min_n):
    if n < min_n: return "мало данных"
    if lb >= 0.95: return "ВЕРИТЬ МОЖНО"
    if lb >= 0.85: return "осторожно"
    return "НЕ ДОВЕРЯТЬ"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--code-base", choices=["eu","ru","all"], default="all")
    ap.add_argument("--min-n", type=int, default=30)
    ap.add_argument("--level", type=int, choices=[2,4], default=4)
    a = ap.parse_args()
    db = os.environ.get("DATABASE_URL", "")
    assert db, "Нужен DATABASE_URL (прод public url)"
    eng = create_engine(db)

    # reviewed_runs = прогоны с >=1 правкой. Берём ВСЕ зелёные таких прогонов (LEFT JOIN corrections).
    # changed = item хоть раз помечен was_changed=true.
    sql = text("""
        WITH reviewed_runs AS (SELECT DISTINCT run_id FROM corrections WHERE run_id IS NOT NULL)
        SELECT  r.code_base                              AS code_base,
                LEFT(i.agent_code, :lvl)                 AS grp,
                i.agent_color                            AS color,
                COALESCE(bool_or(c.was_changed), false)  AS changed
        FROM items i
        JOIN runs r           ON r.id = i.run_id
        JOIN reviewed_runs rr ON rr.run_id = i.run_id
        LEFT JOIN corrections c ON c.item_id = i.id
        WHERE i.agent_code IS NOT NULL AND i.agent_code <> ''
        GROUP BY r.code_base, grp, i.agent_color, i.id
    """)
    rows = eng.connect().execute(sql, {"lvl": a.level}).mappings().all()

    agg = defaultdict(lambda: {"n":0, "false":0})
    overall = defaultdict(lambda: {"n":0, "false":0})
    for r in rows:
        if r["color"] != "green":
            continue
        cb = r["code_base"] or "?"
        if a.code_base != "all" and cb != a.code_base:
            continue
        agg[(cb, r["grp"])]["n"] += 1
        overall[cb]["n"] += 1
        if r["changed"]:
            agg[(cb, r["grp"])]["false"] += 1
            overall[cb]["false"] += 1

    for cb in sorted({k[0] for k in agg}):
        items = sorted([(g,d) for (c,g),d in agg.items() if c==cb], key=lambda x:-x[1]["n"])
        print(f"\n================= code_base = {cb} | по {a.level}-значной =================")
        print(f"{'группа':<8}{'n_green':>8}{'false':>7}{'rel%':>8}{'LB95%':>8}  вердикт")
        print("-"*70)
        for g,d in items:
            n,f=d["n"],d["false"]; s=n-f
            print(f"{g:<8}{n:>8}{f:>7}{(100.0*s/n if n else 0):>7.0f}%{wilson_lower(s,n)*100:>7.0f}%  {verdict(n,wilson_lower(s,n),a.min_n)}")
        o=overall[cb]; n,f=o["n"],o["false"]; s=n-f
        print("-"*70)
        print(f"{'ИТОГО':<8}{n:>8}{f:>7}{(100.0*s/n if n else 0):>7.0f}%{wilson_lower(s,n)*100:>7.0f}%  (весь зелёный)")
    print("\nLB95% = нижняя граница Уилсона. Малая выборка → низкая LB даже при 100% верных.")

if __name__ == "__main__":
    main()
