"""Бэкафилл accuracy_snapshots для 6 согласованных прогонов.
Источник правок:
  - {32,33,34} — живые corrections в проде (чистые, после фикса бага)
  - {22,26,31} — из CSV-бэкапа (в живой базе вычищены)
Товары/цвета — всегда из items в проде. Дата точки — run.created_at.

ЗАПУСК:
  Dry-run (НИЧЕГО не пишет, только показывает):
    DATABASE_URL="<URL>" python3 backfill_snapshots.py
  Запись (после проверки dry-run):
    DATABASE_URL="<URL>" python3 backfill_snapshots.py --write
"""
import csv
import sys
from collections import defaultdict
from database import SessionLocal
from models import Run, Item, Correction, AccuracySnapshot

WRITE = "--write" in sys.argv
BACKUP_CSV = "backup_corrections_20260526_162033.csv"

# run_id -> источник правок
LIVE_RUNS = {32, 33, 34}      # правки из живой таблицы corrections
BACKUP_RUNS = {22, 26, 31}    # правки из CSV-бэкапа
ALL_RUNS = LIVE_RUNS | BACKUP_RUNS

# --- собрать правки из бэкапа: run_id -> set(item_id) с was_changed=True ---
backup_changed = defaultdict(set)
with open(BACKUP_CSV, encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if str(row["was_changed"]).strip().lower() != "true":
            continue
        try:
            rid = int(row["run_id"])
        except (TypeError, ValueError):
            continue
        if rid in BACKUP_RUNS:
            backup_changed[rid].add(int(row["item_id"]))

print(f"Режим: {'ЗАПИСЬ' if WRITE else 'DRY-RUN (ничего не пишется)'}\n")
print(f"{'run':>4} | {'дата':>12} | {'товаров':>7} | {'green':>11} | {'yellow':>11} | {'точн.%':>6} | источник")
print("-" * 90)

with SessionLocal() as s:
    for rid in sorted(ALL_RUNS):
        run = s.get(Run, rid)
        if not run:
            print(f"{rid:>4} | ПРОГОН НЕ НАЙДЕН — пропуск")
            continue
        items = s.query(Item).filter_by(run_id=rid).all()
        green_ids = {it.id for it in items if it.agent_color == "green"}
        yellow_ids = {it.id for it in items if it.agent_color == "yellow"}
        total_items = len(green_ids) + len(yellow_ids)

        if rid in LIVE_RUNS:
            corr = s.query(Correction).filter_by(run_id=rid, was_changed=True).all()
            changed_ids = {c.item_id for c in corr}
            src = "живые corrections"
        else:
            changed_ids = backup_changed.get(rid, set())
            src = "бэкап CSV"

        gch = len(changed_ids & green_ids)
        ych = len(changed_ids & yellow_ids)
        total_changed = gch + ych
        acc = round(100 * (total_items - total_changed) / total_items, 1) if total_items else None
        date_str = run.created_at.strftime("%d.%m %H:%M") if run.created_at else "—"

        print(f"{rid:>4} | {date_str:>12} | {total_items:>7} | "
              f"{str(gch)+'/'+str(len(green_ids)):>11} | {str(ych)+'/'+str(len(yellow_ids)):>11} | "
              f"{str(acc):>6} | {src}")

        if WRITE:
            snap = s.query(AccuracySnapshot).filter_by(run_id=rid).first()
            if snap is None:
                snap = AccuracySnapshot(run_id=rid, snapshot_date=run.created_at,
                                        filename=run.source_filename, is_manual=False)
                s.add(snap)
            snap.snapshot_date = run.created_at
            snap.filename = run.source_filename
            snap.total_items = total_items
            snap.green_count = len(green_ids)
            snap.green_changed = gch
            snap.yellow_count = len(yellow_ids)
            snap.yellow_changed = ych
            snap.accuracy_pct = acc
    if WRITE:
        s.commit()
        print("\n✅ Записано в accuracy_snapshots.")
    else:
        print("\n(DRY-RUN — ничего не записано. Для записи добавь --write)")