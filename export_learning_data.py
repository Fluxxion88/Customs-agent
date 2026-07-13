#!/usr/bin/env python3
"""
export_learning_data.py — READ-ONLY выгрузка для расчёта «сколько исправлений до плато».

Ничего не пишет в БД. Готовит данные для математического анализа sample size:
  1) corrections_timeline.csv — каждое исправление Игоря во времени + накопительные
     счётчики (N, число уникальных кодов/групп) — это «кривая обучения/открытия».
  2) accuracy_timeseries.csv  — точность по прогонам во времени (из accuracy_snapshots).
  3) group_histogram.csv       — распределение исправлений по группам ТН ВЭД (форма хвоста).
  4) В консоль — сводка + оценка непокрытой массы Good-Turing (f1/N) на 3 уровнях.

Группа ТН ВЭД берётся из первых цифр igor_code: gr2 = группа (2 цифры),
gr4 = товарная позиция (4 цифры), full = полный 10-значный код.

Запуск из корня проекта:
    DATABASE_URL="<public_url>" python3 export_learning_data.py            # вся история
    DATABASE_URL="<public_url>" python3 export_learning_data.py --changed-only
    DATABASE_URL="<public_url>" python3 export_learning_data.py --code-base eu

Приложи получившиеся CSV (или вставь печатную сводку) к промпту обеим моделям.
"""
import argparse
import csv
import re
from collections import Counter

from database import SessionLocal
from models import Correction, Run


def norm_code(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed-only", action="store_true",
                    help="только исправления (was_changed=True). По умолчанию — все вердикты Игоря.")
    ap.add_argument("--code-base", default=None,
                    help="фильтр по номенклатуре прогона (напр. eu / ru), чтобы не мешать TARIC и ТН ВЭД")
    args = ap.parse_args()

    s = SessionLocal()
    try:
        # join Run чтобы знать номенклатуру (TARIC vs ТН ВЭД — разные системы кодов)
        q = (s.query(Correction, Run.code_base)
               .outerjoin(Run, Correction.run_id == Run.id))
        if args.code_base:
            q = q.filter(Run.code_base == args.code_base)
        rows = q.all()

        # сортируем по времени правки (None в конец)
        rows.sort(key=lambda r: (r[0].corrected_at is None, r[0].corrected_at))

        # ── 1. corrections_timeline.csv ──
        seen_full, seen_g4, seen_g2 = set(), set(), set()
        n_cum = 0
        timeline = []
        cnt_full, cnt_g4, cnt_g2 = Counter(), Counter(), Counter()
        total_all = 0
        total_changed = 0

        for corr, code_base in rows:
            total_all += 1
            changed = bool(corr.was_changed)
            if changed:
                total_changed += 1
            if args.changed_only and not changed:
                continue

            code = norm_code(corr.igor_code)
            if not code:
                continue
            g2, g4 = code[:2], code[:4]

            n_cum += 1
            is_new_g2 = g2 not in seen_g2
            is_new_g4 = g4 not in seen_g4
            is_new_full = code not in seen_full
            seen_g2.add(g2); seen_g4.add(g4); seen_full.add(code)
            cnt_full[code] += 1; cnt_g4[g4] += 1; cnt_g2[g2] += 1

            timeline.append({
                "corrected_at": corr.corrected_at.isoformat() if corr.corrected_at else "",
                "run_id": corr.run_id,
                "code_base": code_base or "",
                "igor_code": code,
                "group2": g2,
                "group4": g4,
                "was_changed": int(changed),
                "agent_code": norm_code(corr.code_agent),
                "agent_color": corr.agent_color or "",
                "cum_n": n_cum,
                "cum_distinct_full": len(seen_full),
                "cum_distinct_g4": len(seen_g4),
                "cum_distinct_g2": len(seen_g2),
                "new_full": int(is_new_full),
                "new_g4": int(is_new_g4),
                "new_g2": int(is_new_g2),
            })

        with open("corrections_timeline.csv", "w", newline="", encoding="utf-8") as f:
            if timeline:
                w = csv.DictWriter(f, fieldnames=list(timeline[0].keys()))
                w.writeheader()
                w.writerows(timeline)

        # ── 2. accuracy_timeseries.csv ──
        from models import AccuracySnapshot
        snaps = (s.query(AccuracySnapshot)
                   .order_by(AccuracySnapshot.snapshot_date.asc(),
                             AccuracySnapshot.run_id.asc())
                   .all())
        with open("accuracy_timeseries.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["snapshot_date", "run_id", "filename", "total_items",
                        "green_count", "green_changed", "yellow_count",
                        "yellow_changed", "accuracy_pct", "is_manual"])
            for sn in snaps:
                w.writerow([
                    sn.snapshot_date.isoformat() if sn.snapshot_date else "",
                    sn.run_id, sn.filename or "", sn.total_items,
                    sn.green_count, sn.green_changed, sn.yellow_count,
                    sn.yellow_changed,
                    f"{sn.accuracy_pct:.2f}" if sn.accuracy_pct is not None else "",
                    int(bool(sn.is_manual)),
                ])

        # ── 3. group_histogram.csv ──
        with open("group_histogram.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["level", "key", "count"])
            for g2, c in cnt_g2.most_common():
                w.writerow(["group2", g2, c])
            for g4, c in cnt_g4.most_common():
                w.writerow(["group4", g4, c])

        # ── 4. печатная сводка ──
        def gt_missing_mass(counter):
            n = sum(counter.values())
            f1 = sum(1 for v in counter.values() if v == 1)
            return n, len(counter), f1, (f1 / n if n else 0.0)

        print("\n" + "=" * 64)
        print("  СВОДКА ДЛЯ РАСЧЁТА SAMPLE SIZE (вставь в промпт моделям)")
        print("=" * 64)
        flt = f", code_base={args.code_base}" if args.code_base else ""
        mode = "только исправления" if args.changed_only else "все вердикты Игоря"
        print(f"  Режим выгрузки: {mode}{flt}")
        print(f"  Всего записей-вердиктов в corrections: {total_all}")
        print(f"  Из них исправлений (was_changed=True): {total_changed}")
        print(f"  В кривую попало (с непустым igor_code): {n_cum}")
        if timeline:
            print(f"  Период: {timeline[0]['corrected_at'][:10]} … {timeline[-1]['corrected_at'][:10]}")
        print()
        print("  --- Длинный хвост: уникальность и непокрытая масса (Good-Turing P0=f1/N) ---")
        for label, cnt in [("полный 10-знач. код", cnt_full),
                           ("товарная позиция (4 цифры)", cnt_g4),
                           ("группа (2 цифры)", cnt_g2)]:
            n, distinct, f1, p0 = gt_missing_mass(cnt)
            print(f"  {label:<28} N={n:<5} уникальных={distinct:<5} "
                  f"синглтонов f1={f1:<4} → P0≈{p0:.3f}")
        print()
        print("  --- ТОП-10 групп (2 цифры) по числу исправлений ---")
        for g2, c in cnt_g2.most_common(10):
            bar = "█" * min(40, c)
            print(f"  гр.{g2}: {c:>4}  {bar}")
        print()
        print("  Файлы: corrections_timeline.csv, accuracy_timeseries.csv, group_histogram.csv")
        print("  P0 (доля синглтонов) = оценка вероятности, что СЛЕДУЮЩЕЕ исправление")
        print("  откроет ранее не встречавшуюся категорию. Падение P0 со временем =")
        print("  приближение к плато покрытия. Это ключевой вход для пунктов 1–3 промпта.\n")

    finally:
        s.close()


if __name__ == "__main__":
    main()
