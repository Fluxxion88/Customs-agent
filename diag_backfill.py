"""Диагностика перед бэкафиллом accuracy_snapshots. ТОЛЬКО ЧТЕНИЕ (SELECT).
Запуск:  DATABASE_URL="<URL>" python3 diag_backfill.py
По каждому прогону за последние 30 дней: дата, файл, кол-во товаров,
сколько уникальных правок видно в corrections, какую точность ДАЛ БЫ пересчёт.
Таблицу accuracy_snapshots НЕ трогает (на проде её может ещё не быть).
"""
import os
from datetime import datetime, timedelta, timezone
from database import SessionLocal
from models import Run, Item, Correction

CUTOFF = datetime.now(timezone.utc) - timedelta(days=30)

with SessionLocal() as s:
    runs = (s.query(Run)
              .filter(Run.status == "completed", Run.created_at >= CUTOFF)
              .order_by(Run.created_at.asc()).all())
    print(f"Прогонов за 30 дней (completed): {len(runs)}\n")
    print(f"{'run_id':>6} | {'дата':>16} | {'товаров':>7} | {'правок':>6} | "
          f"{'точность%':>9} | файл")
    print("-" * 100)
    total_corr = 0
    zero_runs = 0
    for run in runs:
        items = s.query(Item).filter_by(run_id=run.id).all()
        green_ids = {it.id for it in items if it.agent_color == "green"}
        yellow_ids = {it.id for it in items if it.agent_color == "yellow"}
        total_items = len(green_ids) + len(yellow_ids)
        corr = s.query(Correction).filter_by(run_id=run.id, was_changed=True).all()
        changed_ids = {c.item_id for c in corr}
        gch = len(changed_ids & green_ids)
        ych = len(changed_ids & yellow_ids)
        total_changed = gch + ych
        total_corr += total_changed
        if total_changed == 0:
            zero_runs += 1
        acc = round(100 * (total_items - total_changed) / total_items, 1) if total_items else None
        date_str = run.created_at.strftime("%d.%m %H:%M") if run.created_at else "—"
        print(f"{run.id:>6} | {date_str:>16} | {total_items:>7} | {total_changed:>6} | "
              f"{str(acc):>9} | {(run.source_filename or '')[:45]}")
    print("-" * 100)
    print(f"\nИТОГО уникальных правок по этим прогонам: {total_corr}")
    print(f"Прогонов с 0 правок (точность нарисуется 100%): {zero_runs} из {len(runs)}")
    print("Если у файлов, которые ТОЧНО правили, стоит 0 правок / 100% — значит corrections "
          "по ним подчищены, и такие прогоны в бэкафилл брать нельзя (или вписывать вручную).")