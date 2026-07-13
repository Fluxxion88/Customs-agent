#!/usr/bin/env python3
"""
backup_corrections.py — выгрузка RAG-копилки (corrections + correction_uploads) в CSV.
Ничего не удаляет. Запусти ПЕРЕД wipe.

ЗАПУСК:
    DATABASE_URL="<PROD_PUBLIC_URL>" python3 backup_corrections.py
"""
import os, csv, datetime
from sqlalchemy import create_engine, text

db = os.environ.get("DATABASE_URL", "")
assert db, "Нужен DATABASE_URL (прод)"
eng = create_engine(db)
ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

def dump(table, fname):
    with eng.connect() as cx:
        rows = cx.execute(text(f"SELECT * FROM {table}")).mappings().all()
    if not rows:
        print(f"  {table}: 0 строк (файл не создаю)")
        return 0
    cols = list(rows[0].keys())
    with open(fname, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in cols})
    print(f"  {table}: {len(rows)} строк -> {fname}")
    return len(rows)

print("Бэкап RAG-копилки...")
n1 = dump("corrections", f"backup_corrections_{ts}.csv")
n2 = dump("correction_uploads", f"backup_correction_uploads_{ts}.csv")
print(f"Готово. corrections={n1}, correction_uploads={n2}. Файлы рядом со скриптом.")
