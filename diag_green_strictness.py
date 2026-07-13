#!/usr/bin/env python3
"""
diag_green_strictness.py — READ-ONLY замер ужесточения зелёных.

Считает, как изменится распределение green/yellow, если требовать,
чтобы согласившаяся на финальном коде ПАРА моделей была уверена.

Ничего не пишет в БД (только SELECT). Запуск из корня проекта:

    DATABASE_URL="<public_url>" python3 diag_green_strictness.py            # последние 30 дней
    DATABASE_URL="<public_url>" python3 diag_green_strictness.py --days 60
    DATABASE_URL="<public_url>" python3 diag_green_strictness.py --all
    DATABASE_URL="<public_url>" python3 diag_green_strictness.py --run 34

Два правила-кандидата:
  STRICT  — обе модели согласившейся пары = high  (то, что просил Олег: оба high)
  LOOSE   — хотя бы 2 high среди всех вызванных моделей (GPT/Grok/Arbiter)
            (расходится со STRICT только на арбитражных кейсах)

Метрика точности (~80%) от этого НЕ меняется: точность считается как
(всего − исправленных)/всего по уникальным товарам, независимо от цвета.
Перенос green→yellow не трогает ни числитель, ни знаменатель — это видно
из upsert_accuracy_snapshot в app.py. Меняется только сам сплит green/yellow.
"""
import argparse
import sys
from collections import Counter
from datetime import datetime, timedelta

from database import SessionLocal
from models import Run, Item


def norm(v) -> str:
    return str(v or "").strip().lower()


def is_high(v) -> bool:
    return norm(v) == "high"


def agreeing_pair(p3: dict, p4: dict, p45: dict, phase45_used: bool):
    """Вернуть [(label, confidence), ...] для моделей, согласившихся на финальном коде.
    Определяется по comment из phase4_data. Возвращает также 'unknown' если не распознали."""
    gpt = (p3 or {}).get("confidence")
    grok = (p4 or {}).get("confidence")
    arb = (p45 or {}).get("confidence") if phase45_used else None
    comment = ((p4 or {}).get("comment") or "")

    if "Classifier + Verifier" in comment:
        return [("GPT", gpt), ("Grok", grok)], "gpt+grok"
    if "Classifier + Decider" in comment:
        return [("GPT", gpt), ("Arbiter", arb)], "gpt+arb"
    if "Verifier + Decider" in comment:
        return [("Grok", grok), ("Arbiter", arb)], "grok+arb"
    # comment не распознан — fallback на gpt+grok, но помечаем как unknown
    return [("GPT", gpt), ("Grok", grok)], "unknown"


def survives_strict(pair) -> bool:
    """Обе модели согласившейся пары должны быть high."""
    return len(pair) >= 2 and all(is_high(c) for _, c in pair)


def survives_loose(p3, p4, p45, phase45_used) -> bool:
    """Хотя бы 2 high среди всех реально вызванных моделей."""
    confs = [(p3 or {}).get("confidence"), (p4 or {}).get("confidence")]
    if phase45_used:
        confs.append((p45 or {}).get("confidence"))
    return sum(1 for c in confs if is_high(c)) >= 2


def combo_label(pair) -> str:
    """Напр. 'high/high', 'high/medium', 'medium/medium' — отсортировано для группировки."""
    confs = sorted(norm(c) or "∅" for _, c in pair)
    return "/".join(confs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30, help="окно в днях (по умолчанию 30)")
    ap.add_argument("--all", action="store_true", help="все прогоны, игнорировать дату")
    ap.add_argument("--run", type=int, default=None, help="только один run_id")
    args = ap.parse_args()

    s = SessionLocal()
    try:
        q = s.query(Run)
        if args.run is not None:
            q = q.filter(Run.id == args.run)
        elif not args.all:
            cutoff = datetime.utcnow() - timedelta(days=args.days)
            q = q.filter(Run.created_at >= cutoff)
        runs = q.order_by(Run.created_at.asc(), Run.id.asc()).all()

        if not runs:
            print("Нет прогонов под фильтр.")
            return

        scope = (f"run {args.run}" if args.run is not None
                 else "ВСЕ прогоны" if args.all
                 else f"последние {args.days} дней")
        print(f"\n=== Замер ужесточения зелёных — {scope} ===")
        try:
            print(f"DB: {SessionLocal.kw['bind'].url.host}\n")
        except Exception:
            print()

        # агрегаты по всем прогонам
        g_cur_green = g_cur_yellow = 0
        g_strict_keep = g_strict_flip = 0
        g_loose_keep = g_loose_flip = 0
        g_diverge = 0          # green под LOOSE, но НЕ под STRICT (арбитражные кейсы)
        g_unknown = 0          # green с нераспознанным comment
        combo_hist = Counter()  # распределение зелёных по парам уверенности

        print(f"{'run':>4}  {'дата':<10} {'товаров':>7} "
              f"{'gr→str':>10} {'gr→loose':>10}  файл")
        print("-" * 78)

        per_run = []
        for run in runs:
            items = s.query(Item).filter_by(run_id=run.id).all()
            cur_green = [it for it in items if it.agent_color == "green"]
            cur_yellow = [it for it in items if it.agent_color == "yellow"]

            strict_keep = strict_flip = 0
            loose_keep = loose_flip = 0
            run_diverge = run_unknown = 0

            for it in cur_green:
                p3 = it.phase3_data or {}
                p4 = it.phase4_data or {}
                p45 = it.phase45_data or {}
                used = bool(it.phase45_used)

                pair, kind = agreeing_pair(p3, p4, p45, used)
                combo_hist[combo_label(pair)] += 1
                if kind == "unknown":
                    run_unknown += 1

                st = survives_strict(pair)
                lo = survives_loose(p3, p4, p45, used)
                strict_keep += st
                strict_flip += (not st)
                loose_keep += lo
                loose_flip += (not lo)
                if lo and not st:
                    run_diverge += 1

            total_items = len(cur_green) + len(cur_yellow)
            date_str = run.created_at.strftime("%d.%m") if run.created_at else "—"
            print(f"{run.id:>4}  {date_str:<10} {total_items:>7} "
                  f"{len(cur_green):>3}→{strict_keep:<5} "
                  f"{len(cur_green):>3}→{loose_keep:<5}  "
                  f"{(run.source_filename or '')[:30]}")

            g_cur_green += len(cur_green)
            g_cur_yellow += len(cur_yellow)
            g_strict_keep += strict_keep
            g_strict_flip += strict_flip
            g_loose_keep += loose_keep
            g_loose_flip += loose_flip
            g_diverge += run_diverge
            g_unknown += run_unknown
            per_run.append((run.id, len(cur_green), strict_keep, loose_keep))

        total = g_cur_green + g_cur_yellow
        print("-" * 78)
        print(f"\n--- ИТОГО по {len(runs)} прогонам ({total} товаров с кодом) ---\n")
        print(f"  Сейчас:           green={g_cur_green:<5} yellow={g_cur_yellow}")
        print()
        print(f"  STRICT (оба high):")
        print(f"     green {g_cur_green} → {g_strict_keep}   "
              f"(в жёлтые уйдёт {g_strict_flip})")
        print(f"     yellow {g_cur_yellow} → {g_cur_yellow + g_strict_flip}")
        if g_cur_green:
            print(f"     зелёных останется: {100*g_strict_keep/g_cur_green:.0f}% от текущих")
        print()
        print(f"  LOOSE (≥2 high из 3):")
        print(f"     green {g_cur_green} → {g_loose_keep}   "
              f"(в жёлтые уйдёт {g_loose_flip})")
        print(f"     yellow {g_cur_yellow} → {g_cur_yellow + g_loose_flip}")
        if g_cur_green:
            print(f"     зелёных останется: {100*g_loose_keep/g_cur_green:.0f}% от текущих")
        print()
        print(f"  Расхождение STRICT↔LOOSE: {g_diverge} товаров "
              f"(зелёные только под LOOSE — это арбитражные кейсы,")
        print(f"     где победитель+арбитр НЕ оба high, но 2-й high дал проигравший)")
        if g_unknown:
            print(f"  ⚠️ Нераспознанный comment у {g_unknown} зелёных "
                  f"(fallback на GPT+Grok) — посмотреть отдельно при сомнениях")
        print()
        print("  --- Где сейчас сидят зелёные (пара уверенности согласившихся) ---")
        for combo, n in combo_hist.most_common():
            tag = "  ← остаётся green (STRICT)" if combo == "high/high" else ""
            print(f"     {combo:<16} {n:>5}{tag}")
        print()
        print("  Точность (~80%) НЕ меняется: считается по уникальным правкам, "
              "независимо от цвета.")
        print("  Меняется только сплит green/yellow и подстроки на панели.\n")

    finally:
        s.close()


if __name__ == "__main__":
    main()
